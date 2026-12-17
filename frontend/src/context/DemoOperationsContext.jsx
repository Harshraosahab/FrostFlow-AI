import { createContext, useContext, useMemo, useState } from "react";
import {
  INITIAL_ALLOCATION_QUEUE,
  INITIAL_DEMO_NOTIFICATIONS,
  INITIAL_INVENTORY_ITEMS,
  INITIAL_RELIEF_REQUESTS,
} from "../data/demoData";

const DemoOperationsContext = createContext(null);

function deriveStockStatus(availableQuantity) {
  if (availableQuantity <= 100) {
    return "Critical";
  }
  if (availableQuantity <= 250) {
    return "Low Stock";
  }
  return "Healthy";
}

export function DemoOperationsProvider({ children }) {
  const [requests, setRequests] = useState(INITIAL_RELIEF_REQUESTS);
  const [inventory, setInventory] = useState(INITIAL_INVENTORY_ITEMS);
  const [allocations] = useState(INITIAL_ALLOCATION_QUEUE);
  const [notifications, setNotifications] = useState(INITIAL_DEMO_NOTIFICATIONS);

  const addDemoRequest = (newRequest) => {
    const nextNumber = 2042 + (requests.length - INITIAL_RELIEF_REQUESTS.length);
    const created = {
      id: `REQ-${nextNumber}`,
      requesterName: newRequest.requesterName.trim(),
      location: newRequest.location.trim(),
      category: newRequest.category,
      quantity: Number(newRequest.quantity),
      unit: "units",
      priority: newRequest.priority,
      status: "Pending",
      date: new Date().toISOString().slice(0, 10),
      description: newRequest.description.trim(),
      isDemo: true,
    };
    setRequests((prev) => [created, ...prev]);
    return created;
  };

  const addDemoInventoryItem = (newItem) => {
    const nextNumber = 107 + (inventory.length - INITIAL_INVENTORY_ITEMS.length);
    const availableQty = Number(newItem.availableQuantity);
    const reservedQty = Number(newItem.reservedQuantity || 0);
    const created = {
      id: `INV-${nextNumber}`,
      supplyName: newItem.supplyName.trim(),
      category: newItem.category,
      availableQuantity: availableQty,
      reservedQuantity: reservedQty,
      unit: newItem.unit.trim(),
      warehouse: newItem.warehouse.trim(),
      lastUpdated: "Just now (session)",
      stockStatus: deriveStockStatus(availableQty),
      isDemo: true,
    };
    setInventory((prev) => [created, ...prev]);
    return created;
  };

  const markAllNotificationsRead = () => {
    setNotifications((prev) => prev.map((item) => ({ ...item, read: true })));
  };

  const value = useMemo(
    () => ({
      requests,
      inventory,
      allocations,
      notifications,
      addDemoRequest,
      addDemoInventoryItem,
      markAllNotificationsRead,
    }),
    [requests, inventory, allocations, notifications]
  );

  return (
    <DemoOperationsContext.Provider value={value}>
      {children}
    </DemoOperationsContext.Provider>
  );
}

export function useDemoOperations() {
  const ctx = useContext(DemoOperationsContext);
  if (!ctx) {
    throw new Error("useDemoOperations must be used inside DemoOperationsProvider");
  }
  return ctx;
}
