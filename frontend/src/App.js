import { IntegrationForm } from './integration-form';
import { Box, Container, Typography } from '@mui/material';

function App() {
  return (
    <Box sx={{ minHeight: '100vh', py: { xs: 4, md: 8 } }}>
      <Container maxWidth='md'>
        <Typography variant='h4' fontWeight={700} gutterBottom>
          Integration Dashboard
        </Typography>
        <Typography variant='body1' color='text.secondary' sx={{ mb: 3 }}>
          Connect your tools with OAuth and load synchronized items.
        </Typography>
        <IntegrationForm />
      </Container>
    </Box>
  );
}

export default App;
