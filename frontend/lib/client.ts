"use client";

import { createApi } from "./api";
import { getSupabase } from "./supabase";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export const api = createApi(async () => {
  const { data } = await getSupabase().auth.getSession();
  return data.session?.access_token ?? null;
}, API_URL);
