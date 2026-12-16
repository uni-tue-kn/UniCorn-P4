import React, { createContext, useContext, useState, useEffect, useRef } from 'react';
import axios from 'axios'

const SwitchContext = createContext({});

export function useSwitch() {
    return useContext(SwitchContext);
}

export function SwitchProvider({ children }) {

    const [currentSwitchID, setCurrentSwitchID] = useState(() => {
        const storedSwitchID = localStorage.getItem('currentSwitchID');
        try { return storedSwitchID ? JSON.parse(storedSwitchID) : null; } catch { return null; }
    });
    const [switches, setSwitches] = useState([]);
    const [switchesOnline, setSwitchesOnline] = useState({ "switches_online": [] });
    const [historySwitches, setHistorySwitches] = useState([]);

    const [updateLog, setUpdateLog] = useState(true);
    const [limit, setLimit] = useState(200);
    const selection = useRef(currentSwitchID);
    selection.current = currentSwitchID;
    const switchRequest = useRef(0);


    useEffect(() => {
        localStorage.setItem('currentSwitchID', JSON.stringify(currentSwitchID));
    }, [currentSwitchID]);



    function getSwitches() {
        const selectedWhenRequested = selection.current;
        const request = ++switchRequest.current;
        axios
            .get("/switches/active", {
                params: {
                    switch_id: currentSwitchID
                }
            })
            .then(res => {
                if (request !== switchRequest.current) return;
                setSwitches(res.data['connections']);
                setCurrentSwitchID(selected => selected !== selectedWhenRequested || res.data.connections.some(s => s.device_id === selected) ? selected : null);
            })
            .catch(err => {
                console.log(err);
            });
    }

    function getSwitchesOnline() {
        axios
            // TODO dont hardcode the netsim api here
            .get("/netsim/switches/online", {
            })
            .then(res => {
                setSwitchesOnline(res.data);
            })
            .catch(err => {
                console.log(err);
            });
    }

    function getHistorySwitches() {
        axios
            .get("/switches/known")
            .then(res => {
                setHistorySwitches(res.data);
            })
            .catch(err => {
                console.log(err);
            });
    }

    useEffect(getSwitches, []);
    useEffect(getSwitchesOnline, []);
    useEffect(getHistorySwitches, []);

    function deleteSwitch(device_id) {
        axios
            .delete("/switches/active", {
                data: {
                    device_id: device_id
                }
            })
            .then(res => {
                setCurrentSwitchID(selected => selected === device_id ? null : selected);
                getSwitches();
                getHistorySwitches();
            })
            .catch(err => {
                console.log(err)
            });
    }

    return (
        <SwitchContext.Provider value={{ switchesOnline, getSwitchesOnline, switches, getSwitches, currentSwitchID, setCurrentSwitchID, deleteSwitch, historySwitches, getHistorySwitches, updateLog, setUpdateLog, limit, setLimit }}>
            {children}
        </SwitchContext.Provider>
    )
}
