export interface Device {
  id: string;
  user_id: string;
  room_id: string | null;
  name: string;
  llm_config: Record<string, unknown>;
  created_at: string;
}
