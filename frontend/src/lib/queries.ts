import { useQuery } from "@tanstack/react-query";

import { useAuth } from "../app/auth";
import type { Machine } from "../demo/types";
import { type MachineRecord, mastersApi, rfqApi } from "./backend";

export const useCustomers = () => useQuery({ queryKey: ["customers"], queryFn: rfqApi.customers });

/** Live machines, materials, secondary processes and tools. */
export function useMasters() {
  return useQuery({
    queryKey: ["masters"],
    queryFn: async () => {
      const [machines, materials, processes, tools] = await Promise.all([
        mastersApi.machines.list(),
        mastersApi.materials.list(),
        mastersApi.processes.list(),
        mastersApi.tools.list(),
      ]);
      return { machines, materials, processes, tools };
    },
  });
}

const num = (v: string | null) => (v === null ? null : Number(v));

/** The shape the (browser-side) feasibility and planning rules work with. */
export function toRuleMachine(m: MachineRecord): Machine {
  return {
    id: m.id, name: m.name, machine_type: m.machine_type, make: m.make, model: m.model,
    max_diameter_mm: num(m.max_diameter_mm), max_length_mm: num(m.max_length_mm),
    travel_x_mm: num(m.travel_x_mm), travel_y_mm: num(m.travel_y_mm), travel_z_mm: num(m.travel_z_mm),
    achievable_tolerance_mm: m.achievable_tolerance_mm, achievable_ra_um: m.achievable_ra_um, operations: m.operations,
    hourly_rate: m.current_rate?.hourly_rate ?? "", is_available: m.is_available,
  };
}

export const useRuleMachines = () =>
  useQuery({ queryKey: ["machines"], queryFn: mastersApi.machines.list, select: (list) => list.map(toRuleMachine) });

/** The signed-in organisation (from /auth/me). */
export function useOrganization() {
  const { organization } = useAuth();
  if (!organization) throw new Error("No organisation selected");
  return organization;
}
