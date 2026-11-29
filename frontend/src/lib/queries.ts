import { useQuery } from "@tanstack/react-query";

import { useAuth } from "../app/auth";
import { mastersApi, rfqApi } from "./backend";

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

/** The signed-in organisation (from /auth/me). */
export function useOrganization() {
  const { organization } = useAuth();
  if (!organization) throw new Error("No organisation selected");
  return organization;
}
