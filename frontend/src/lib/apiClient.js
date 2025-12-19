import axios from "axios";

export const SIM_API = axios.create({
  baseURL: import.meta.env.VITE_SIM_BASE_URL,  // e.g. https://.../api
});

export const LLM_API = axios.create({
  baseURL: import.meta.env.VITE_LLM_BASE_URL,  // e.g. http://localhost:8000
});
