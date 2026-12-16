import React from 'react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen } from '@testing-library/react';
import axios from 'axios';
import { SwitchProvider, useSwitch } from '../../../Contexts/SwitchContext';
import MenuLogs from './MenuLogs';

vi.mock('axios', () => ({ default: { get: vi.fn() } }));

function Viewer({ open }) {
    const { setCurrentSwitchID } = useSwitch();
    return <>
        <button onClick={() => setCurrentSwitchID(2)}>Select s2</button>
        {open && <MenuLogs />}
    </>;
}

const tree = open => <SwitchProvider><Viewer open={open} /></SwitchProvider>;
let logs;
beforeEach(() => {
    vi.useFakeTimers();
    localStorage.setItem('currentSwitchID', '1');
    logs = vi.fn(async ({ params }) => ({ data: { content: params.file } }));
    axios.get.mockImplementation((url, options) => url === '/netsim/topology/logs' ? logs(options)
        : Promise.resolve({ data: { connections: [{ device_id: 1, name: 's1' }, { device_id: 2, name: 's2' }] } }));
});
afterEach(() => { vi.useRealTimers(); localStorage.clear(); });

it('polls only when open and never displays the wrong switch while paused', async () => {
    const { rerender } = render(tree(false));
    await act(async () => vi.advanceTimersByTimeAsync(5000));
    expect(logs).not.toHaveBeenCalled();
    await act(async () => rerender(tree(true)));
    expect(screen.getByText('s1.log')).toBeVisible();
    await act(async () => vi.advanceTimersByTimeAsync(2000));
    expect(logs).toHaveBeenCalledTimes(2);
    fireEvent.click(screen.getByText('Stop Refresh'));
    expect(screen.getByText('s1.log')).toBeVisible();
    fireEvent.click(screen.getByText('Select s2'));
    expect(screen.queryByText('s1.log')).toBeNull();
    expect(screen.getByText('Log refresh paused.')).toBeVisible();
    await act(async () => vi.advanceTimersByTimeAsync(5000));
    expect(logs).toHaveBeenCalledTimes(2);
    await act(async () => fireEvent.click(screen.getByText('Start Refresh')));
    expect(screen.getByText('s2.log')).toBeVisible();
    rerender(tree(false));
    await act(async () => vi.advanceTimersByTimeAsync(5000));
    expect(logs).toHaveBeenCalledTimes(3);
});

it('cancels a slow request and ignores its late response', async () => {
    let finish;
    logs.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
    render(tree(true));
    await act(async () => vi.advanceTimersByTimeAsync(5000));
    expect(logs).toHaveBeenCalledTimes(1);
    await act(async () => fireEvent.click(screen.getByText('Select s2')));
    expect(logs.mock.calls[0][0].signal.aborted).toBe(true);
    await act(async () => finish({ data: { content: 'stale' } }));
    expect(screen.getByText('s2.log')).toBeVisible();
});
