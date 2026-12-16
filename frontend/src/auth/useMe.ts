import { useQuery, useQueryClient } from '@tanstack/react-query';
import { authApi, Me } from '../api/auth';

export const ME_KEY = ['me'] as const;

/** The signed-in user (null when signed out). The server is the only source of truth for the role. */
export const useMe = () =>
  useQuery({
    queryKey: ME_KEY,
    queryFn: authApi.me,
    staleTime: 60_000,
    retry: 1,
  });

/** Replace the cached user after login, MFA or logout without another round trip. */
export const useSetMe = () => {
  const queryClient = useQueryClient();
  return (me: Me | null) => {
    queryClient.setQueryData(ME_KEY, me);
    if (me === null) {
      // On sign-out, drop the previous user's data from memory; keep the (now null) user query alive.
      queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== ME_KEY[0] });
    }
  };
};
