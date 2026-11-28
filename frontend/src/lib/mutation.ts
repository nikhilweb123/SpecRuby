import { useMutation, useQueryClient } from "@tanstack/react-query";

import { useToast } from "../components/ui/Toast";

/**
 * useMutation with the app's conventions: on success invalidate all queries (the demo store is small) and
 * optionally toast; on failure toast the server's message. Components still get isPending/error for inline UI.
 */
export function useAppMutation<TVars, TResult>(
  fn: (vars: TVars) => Promise<TResult>,
  options: { success?: string | ((result: TResult) => string); onSuccess?: (result: TResult) => void } = {},
) {
  const queryClient = useQueryClient();
  const toast = useToast();
  return useMutation({
    mutationFn: fn,
    onSuccess: async (result) => {
      await queryClient.invalidateQueries();
      if (options.success) toast(typeof options.success === "function" ? options.success(result) : options.success);
      options.onSuccess?.(result);
    },
    onError: (error) => toast(error instanceof Error ? error.message : "Something went wrong", "error"),
  });
}
