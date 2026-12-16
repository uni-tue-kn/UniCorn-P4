import React, { useEffect, useState } from 'react'
import axios from 'axios'

import { useSwitch } from '../../../Contexts/SwitchContext'

import { Box, Typography, Grid, Paper, Button, Select, MenuItem, FormControl, InputLabel } from '@mui/material';

function MenuLogs() {
    const { switches, currentSwitchID, setLimit, limit, updateLog, setUpdateLog } = useSwitch();
    const name = switches.find(item => item.device_id === currentSwitchID)?.name;
    const [snapshot, setSnapshot] = useState(null);
    const matches = snapshot && snapshot.id === currentSwitchID && snapshot.name === name && snapshot.limit === limit;

    useEffect(() => {
        if (!name || !updateLog) return;
        const controller = new AbortController();
        let timer;
        async function refresh() {
            const file = name + '.log';
            let content;
            try {
                const response = await axios.get('/netsim/topology/logs', {
                    params: { file, limit }, signal: controller.signal, timeout: 10000,
                });
                content = response.data.content || 'Log file is empty.';
            } catch (error) {
                content = error.response?.status === 404
                    ? 'Could not find log file ' + file + '. Check that the switch name matches the topology.'
                    : 'Could not load switch logs.';
            }
            if (controller.signal.aborted) return;
            setSnapshot({ id: currentSwitchID, name, limit, content });
            timer = setTimeout(refresh, 2000);
        }
        refresh();
        return () => { controller.abort(); clearTimeout(timer); };
    }, [currentSwitchID, name, limit, updateLog]);

    // Toggle refresh state
    const toggleRefresh = () => {
        setUpdateLog(prev => !prev);
    };

    // Handle limit change
    const handleLimitChange = (event) => {
        const newLimit = event.target.value;
        setLimit(newLimit);
    };

    return (
        <Box sx={{ flexGrow: 1 }}>
            <Typography variant='h5' gutterBottom>Switch Log File</Typography>
            <Grid container spacing={2} alignItems="center">
                {/* Refresh Button */}
                <Grid>
                    <Button variant="contained" color={updateLog ? "secondary" : "primary"} onClick={toggleRefresh}>
                        {updateLog ? "Stop Refresh" : "Start Refresh"}
                    </Button>
                </Grid>

                {/* Log Limit Selector */}
                <Grid>
                    <FormControl>
                        <InputLabel>Limit</InputLabel>
                        <Select value={limit} onChange={handleLimitChange}>
                            <MenuItem value={50}>50</MenuItem>
                            <MenuItem value={100}>100</MenuItem>
                            <MenuItem value={200}>200</MenuItem>
                            <MenuItem value={500}>500</MenuItem>
                        </Select>
                    </FormControl>
                </Grid>
            </Grid>

            <Grid container >
                <Grid size={{ xs: 12, xl: 10 }}>
                <Paper sx={{ padding: '16px', whiteSpace: 'pre-wrap', fontFamily: 'monospace' }} elevation={3}>
                        {!name ? 'Select a switch to view logs.' : matches ? snapshot.content : updateLog ? 'Loading logs...' : 'Log refresh paused.'}
                    </Paper>
                </Grid>
            </Grid>
        </Box>
    )
}

export default MenuLogs
