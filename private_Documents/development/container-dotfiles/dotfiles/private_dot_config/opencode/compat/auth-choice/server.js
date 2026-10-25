import { setupChoice } from './compat.mjs';
export default {
  id: 'anthropic-tool-choice-compat',
  server: async () => ({}),
  setup: (context) => setupChoice(context, new URL('./', import.meta.url)),
};
