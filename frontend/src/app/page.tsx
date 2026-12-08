"use client";

import { useState } from "react";
import FunctionalDashboard from "@/components/FunctionalDashboard";
import ShowcaseHUD from "@/components/ShowcaseHUD";

export default function Home() {
  const [dashboardOpen, setDashboardOpen] = useState(false);
  const [initialTarget, setInitialTarget] = useState("");
  const [activeTab, setActiveTab] = useState(0);
  const [subMode, setSubMode] = useState("BTC / USD");

  return dashboardOpen ? (
    <FunctionalDashboard
      initialTarget={initialTarget}
      onBack={() => setDashboardOpen(false)}
    />
  ) : (
    <ShowcaseHUD
      activeTab={activeTab}
      setActiveTab={setActiveTab}
      subMode={subMode}
      setSubMode={setSubMode}
      onOpenDashboard={(target) => {
        setInitialTarget(target ?? "");
        setDashboardOpen(true);
      }}
    />
  );
}
