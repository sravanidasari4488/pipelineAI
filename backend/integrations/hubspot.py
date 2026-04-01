import asyncio
import json
import secrets
from datetime import datetime
from urllib.parse import quote

import httpx
import requests
from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse

from integrations.integration_item import IntegrationItem
from redis_client import add_key_value_redis, delete_key_redis, get_value_redis


CLIENT_ID = '90c79cd7-d31b-4303-ac92-4a75997f1ba0'
CLIENT_SECRET = 'ca882188-7218-4866-a957-4dba82fd5b7b'
REDIRECT_URI = 'http://localhost:8000/integrations/hubspot/oauth2callback'
SCOPES = 'oauth crm.objects.contacts.read crm.objects.companies.read crm.objects.deals.read'
AUTHORIZATION_URL = (
    'https://app.hubspot.com/oauth/authorize'
    f'?client_id={CLIENT_ID}'
    f'&redirect_uri={quote(REDIRECT_URI, safe="")}'
    f'&scope={quote(SCOPES, safe="")}'
)
TOKEN_URL = 'https://api.hubapi.com/oauth/v1/token'
TOKEN_INFO_URL = 'https://api.hubapi.com/oauth/v1/access-tokens'


async def authorize_hubspot(user_id, org_id):
    state_data = {
        'state': secrets.token_urlsafe(32),
        'user_id': user_id,
        'org_id': org_id,
    }
    encoded_state = json.dumps(state_data)
    await add_key_value_redis(
        f'hubspot_state:{org_id}:{user_id}',
        encoded_state,
        expire=600,
    )
    return f'{AUTHORIZATION_URL}&state={quote(encoded_state, safe="")}'


async def oauth2callback_hubspot(request: Request):
    if request.query_params.get('error'):
        raise HTTPException(
            status_code=400,
            detail=request.query_params.get('error_description')
            or request.query_params.get('error'),
        )

    code = request.query_params.get('code')
    encoded_state = request.query_params.get('state')
    if not code or not encoded_state:
        raise HTTPException(status_code=400, detail='Missing code or state.')

    state_data = json.loads(encoded_state)
    original_state = state_data.get('state')
    user_id = state_data.get('user_id')
    org_id = state_data.get('org_id')

    saved_state = await get_value_redis(f'hubspot_state:{org_id}:{user_id}')
    if not saved_state or original_state != json.loads(saved_state).get('state'):
        raise HTTPException(status_code=400, detail='State does not match.')

    async with httpx.AsyncClient() as client:
        response, _ = await asyncio.gather(
            client.post(
                TOKEN_URL,
                data={
                    'grant_type': 'authorization_code',
                    'client_id': CLIENT_ID,
                    'client_secret': CLIENT_SECRET,
                    'redirect_uri': REDIRECT_URI,
                    'code': code,
                },
                headers={'Content-Type': 'application/x-www-form-urlencoded'},
            ),
            delete_key_redis(f'hubspot_state:{org_id}:{user_id}'),
        )

    if response.status_code != 200:
        raise HTTPException(status_code=400, detail=response.text)

    await add_key_value_redis(
        f'hubspot_credentials:{org_id}:{user_id}',
        json.dumps(response.json()),
        expire=600,
    )

    close_window_script = """
    <html>
        <script>
            window.close();
        </script>
    </html>
    """
    return HTMLResponse(content=close_window_script)


async def get_hubspot_credentials(user_id, org_id):
    credentials = await get_value_redis(f'hubspot_credentials:{org_id}:{user_id}')
    if not credentials:
        raise HTTPException(status_code=400, detail='No credentials found.')
    credentials = json.loads(credentials)
    await delete_key_redis(f'hubspot_credentials:{org_id}:{user_id}')
    return credentials


async def create_integration_item_metadata_object(response_json, item_type, portal_id):
    properties = response_json.get('properties', {})
    object_id = response_json.get('id')
    created_at = properties.get('createdate')
    updated_at = properties.get('hs_lastmodifieddate')

    if item_type == 'Contact':
        name = f"{properties.get('firstname', '')} {properties.get('lastname', '')}".strip()
        name = name or properties.get('email') or f'Contact {object_id}'
    elif item_type == 'Company':
        name = properties.get('name') or properties.get('domain') or f'Company {object_id}'
    elif item_type == 'Deal':
        name = properties.get('dealname') or f'Deal {object_id}'
    else:
        name = f'{item_type} {object_id}'

    return IntegrationItem(
        id=f'{object_id}_{item_type}',
        type=item_type,
        name=name,
        creation_time=datetime.fromisoformat(created_at.replace('Z', '+00:00')) if created_at else None,
        last_modified_time=datetime.fromisoformat(updated_at.replace('Z', '+00:00')) if updated_at else None,
        url=f'https://app.hubspot.com/contacts/{portal_id}/record/0-1/{object_id}',
    )


def _fetch_hubspot_objects(access_token, object_type, properties):
    url = f'https://api.hubapi.com/crm/v3/objects/{object_type}'
    headers = {'Authorization': f'Bearer {access_token}'}
    params = {'limit': 100, 'properties': ','.join(properties)}
    all_results = []

    while True:
        response = requests.get(url, headers=headers, params=params, timeout=30)
        if response.status_code != 200:
            raise HTTPException(status_code=400, detail=response.text)

        payload = response.json()
        all_results.extend(payload.get('results', []))

        paging = payload.get('paging', {})
        next_page = paging.get('next', {})
        after = next_page.get('after')
        if not after:
            break
        params['after'] = after

    return all_results


def _get_hubspot_portal_id(access_token):
    token_info_response = requests.get(
        f'{TOKEN_INFO_URL}/{access_token}',
        timeout=30,
    )
    if token_info_response.status_code != 200:
        raise HTTPException(status_code=400, detail=token_info_response.text)

    token_info = token_info_response.json()
    portal_id = token_info.get('hub_id')
    if not portal_id:
        raise HTTPException(status_code=400, detail='Unable to resolve HubSpot portal ID.')
    return portal_id


def _serialize_integration_item(item: IntegrationItem) -> dict:
    serialized = {}
    for key, value in vars(item).items():
        if value is None:
            continue
        if isinstance(value, datetime):
            serialized[key] = value.isoformat()
        else:
            serialized[key] = value
    return serialized


async def get_items_hubspot(credentials):
    credentials = json.loads(credentials)
    access_token = credentials.get('access_token')
    if not access_token:
        raise HTTPException(status_code=400, detail='Missing access token.')
    portal_id = _get_hubspot_portal_id(access_token)

    objects_to_fetch = [
        ('contacts', 'Contact', ['firstname', 'lastname', 'email', 'createdate', 'hs_lastmodifieddate']),
        ('companies', 'Company', ['name', 'domain', 'createdate', 'hs_lastmodifieddate']),
        ('deals', 'Deal', ['dealname', 'amount', 'dealstage', 'createdate', 'hs_lastmodifieddate']),
    ]

    integration_items = []
    for object_endpoint, item_type, properties in objects_to_fetch:
        for obj in _fetch_hubspot_objects(access_token, object_endpoint, properties):
            integration_items.append(
                await create_integration_item_metadata_object(obj, item_type, portal_id)
            )

    readable_items = [_serialize_integration_item(item) for item in integration_items]
    print('list_of_integration_item_metadata:')
    print(json.dumps(readable_items, indent=2))
    return integration_items