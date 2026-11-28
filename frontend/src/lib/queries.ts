import { useQuery } from "@tanstack/react-query";

import { useAuth } from "../app/auth";
import { getMasters } from "../demo/service";
import { rfqApi } from "./backend";

export const useCustomers = () => useQuery({ queryKey: ["customers"], queryFn: rfqApi.customers });

/** Machines and materials (still a browser demo module). */
export const useMasters = () => useQuery({ queryKey: ["masters"], queryFn: getMasters });

/** The signed-in organisation (from /auth/me). */
export function useOrganization() {
  const { organization } = useAuth();
  if (!organization) throw new Error("No organisation selected");
  return organization;
}
