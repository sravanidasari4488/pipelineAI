import { useState } from 'react';
import {
    Box,
    TextField,
    Button,
    Paper,
    Stack,
    Typography,
} from '@mui/material';
import axios from 'axios';

const endpointMapping = {
    'Notion': 'notion',
    'Airtable': 'airtable',
    'HubSpot': 'hubspot',
};

export const DataForm = ({ integrationType, credentials }) => {
    const [loadedData, setLoadedData] = useState(null);
    const endpoint = endpointMapping[integrationType];
    const prettyData = loadedData ? JSON.stringify(loadedData, null, 2) : '';

    const handleLoad = async () => {
        try {
            const formData = new FormData();
            formData.append('credentials', JSON.stringify(credentials));
            const response = await axios.post(`http://localhost:8000/integrations/${endpoint}/load`, formData);
            const data = response.data;
            setLoadedData(data);
        } catch (e) {
            alert(e?.response?.data?.detail);
        }
    }

    return (
        <Paper elevation={1} sx={{ p: 3, borderRadius: 2 }}>
            <Typography variant='subtitle1' fontWeight={600}>
                Loaded Data
            </Typography>
            <Typography variant='body2' color='text.secondary' sx={{ mt: 0.5 }}>
                Inspect records returned from the selected integration.
            </Typography>
            <Box display='flex' flexDirection='column' width='100%'>
                <TextField
                    label='Loaded Data'
                    value={prettyData}
                    sx={{mt: 2}}
                    InputLabelProps={{ shrink: true }}
                    multiline
                    minRows={8}
                    disabled
                    fullWidth
                />
                <Stack direction='row' spacing={1.5} sx={{ mt: 2 }}>
                    <Button
                        onClick={handleLoad}
                        variant='contained'
                        size='large'
                    >
                        Load Data
                    </Button>
                    <Button
                        onClick={() => setLoadedData(null)}
                        variant='outlined'
                        size='large'
                    >
                        Clear Data
                    </Button>
                </Stack>
            </Box>
        </Paper>
    );
}
