import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { api, ApiError, UNAUTHORIZED_EVENT } from './api';
import { APPROVER_ROLES, CONSOLE_ROLES, type MeResponse, type Role, type User } from './types';

export const ME_KEY = ['me'] as const;

export function useMe() {
  return useQuery<MeResponse, ApiError>({
    queryKey: ME_KEY,
    queryFn: () => api<MeResponse>('/auth/me'),
    retry: (count, err) => err.status === 0 && count < 2,
    staleTime: 60_000,
  });
}

/** The site opens without sign-in (OPEN_ACCESS_USER on the server). */
export function useOpenAccess(): boolean {
  return useMe().data?.open_access === true;
}

export function useUser(): User | null {
  return useMe().data?.user ?? null;
}

export function homeFor(role: Role): string {
  return role === 'wall' ? '/wall' : '/console';
}

export const canUseConsole = (role: Role | undefined) => !!role && CONSOLE_ROLES.includes(role);
export const canApprove = (role: Role | undefined) => !!role && APPROVER_ROLES.includes(role);
export const isAdmin = (role: Role | undefined) => role === 'admin';

export function useLogin() {
  const qc = useQueryClient();
  return useMutation<{ user: User }, ApiError, { username: string; password: string }>({
    mutationFn: (body) => api('/auth/login', { method: 'POST', body }),
    onSuccess: async () => {
      qc.removeQueries();
      await qc.fetchQuery({ queryKey: ME_KEY, queryFn: () => api<MeResponse>('/auth/me') });
    },
  });
}

export function useLogout() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  return useMutation<unknown, ApiError>({
    mutationFn: () => api('/auth/logout', { method: 'POST' }),
    onSettled: () => {
      qc.clear();
      navigate('/login', { replace: true });
    },
  });
}

/** When any request finds the session gone, drop cached data and go back to sign-in. */
export function useSessionExpiry() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  useEffect(() => {
    const onExpired = () => {
      qc.clear();
      navigate('/login', { replace: true, state: { expired: true } });
    };
    window.addEventListener(UNAUTHORIZED_EVENT, onExpired);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onExpired);
  }, [qc, navigate]);
}
