import { setupServer } from 'msw/node';
import { handlers } from './handlers';

/** Mock API for Vitest. Tests add their own /api/v1 handlers with server.use(). */
export const server = setupServer(...handlers);
