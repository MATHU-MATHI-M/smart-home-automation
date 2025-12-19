// src/App.jsx
import React from "react";
import "./App.css";

import HeaderBar from "./components/HeaderBar";
import KpiRow from "./components/KpiRow";
import EnergyChart from "./components/EnergyChart";
import DevicesPanel from "./components/DevicesPanel";
import CommandPanel from "./components/CommandPanel";
import PowerConsumptionStats from "./components/PowerConsumptionStats";
import DailyEnergyComparison from "./components/DailyEnergyComparison";

import { useSensors } from "./hooks/useSensors";
import { useHistory } from "./hooks/useHistory";
import { useDevices } from "./hooks/useDevices";
import { useDevicePowerHistory } from "./hooks/useDevicePowerHistory";

import { calculateDevicePowerStats } from "./utils/powerAnalysis";
import { computeOnHoursPerDevice } from "./utils/onHours";

export default function App() {
  const { sensors, loading: sensorsLoading } = useSensors();
  const { history, loading: historyLoading } = useHistory(200);
  const { devices, loading: devicesLoading, updateDevice } = useDevices();

  // Optional: if you're using this hook for deeper analytics/graphs
  const powerAnalysis = useDevicePowerHistory(history, devices);

  // Total power: prefer backend sensor, else compute from devices' rated power
  const backendPower = sensors?.power_total_kw;
  let computedPower = null;
  if (!backendPower && devices?.length) {
    computedPower = devices
      .filter((d) => d.state?.on)
      .reduce(
        (sum, d) => sum + (d.metadata?.rated_power_kw || d.power_kw || 0),
        0
      );
  }
  const totalPower = backendPower ?? computedPower ?? 0;

  // Current power capacity / stats across all devices
  const powerStats = calculateDevicePowerStats(devices || []);

  // FIXED: Only ONE declaration here + console logs
  const onHoursPerDevice = computeOnHoursPerDevice(history || []);
  console.table(onHoursPerDevice);  // Clean table view of all devices + hours
  console.log("Full history sample:", history?.[0]);  // Check if devices array exists

  const handleToggleDevice = async (device) => {
    const currentOn = !!device.state?.on;
    await updateDevice(device.id, { on: !currentOn });
  };

  return (
    <div className="app-shell">
      <HeaderBar />

      {!sensorsLoading && (
        <KpiRow sensors={sensors} devices={devices} />
      )}

      <div className="layout-grid">
        <div className="layout-main">
          <div className="panel">
            <h3>Energy & Temperature over Time</h3>
            {!historyLoading && <EnergyChart history={history} />}
          </div>

          {!devicesLoading && (
            <PowerConsumptionStats
              devices={devices}
              totalCurrentPower={powerStats.totalCurrentPower}
              totalCapacity={powerStats.totalCapacity}
            />
          )}

          {!historyLoading && (
            <DailyEnergyComparison history={history} />
          )}

          <CommandPanel />
        </div>

        <div className="layout-side">
          {!devicesLoading && (
            <DevicesPanel
              devices={devices}
              totalPower={totalPower}
              onToggle={handleToggleDevice}
              onHours={onHoursPerDevice}
            />
          )}
        </div>
      </div>
    </div>
  );
}
