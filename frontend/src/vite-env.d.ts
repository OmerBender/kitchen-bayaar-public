/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_MODE?: "http" | "mock";
  readonly VITE_API_BASE?: string;
  readonly VITE_ROUTER?: "hash" | "browser";
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
