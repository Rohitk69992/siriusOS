import { workspaceService as legacy } from './mock/mockWorkspaceService';
import { serverWorkspace } from './serverWorkspace';
export { MAX_PROTOTYPE_FILE_BYTES } from './mock/mockWorkspaceService';

declare const __SIRIUS_WORKSPACE_MODE__: string;
export const readback = __SIRIUS_WORKSPACE_MODE__ === 'server-review';
export const serverMode = ['server-test','server-review','server'].includes(__SIRIUS_WORKSPACE_MODE__);
if (!serverMode && __SIRIUS_WORKSPACE_MODE__ !== 'legacy') throw new Error('Invalid workspace mode.');
export const workspaceService = serverMode
  ? { ...serverWorkspace, getCleanupStatus: async () => undefined }
  : legacy;
