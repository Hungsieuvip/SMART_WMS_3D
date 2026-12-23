export interface PaginationMeta {
  page: number;
  page_size: number;
  total_items: number;
  total_pages: number;
}

export interface ApiMeta {
  request_id: string;
  timestamp: string;
  pagination?: PaginationMeta;
}

export interface ApiResponse<T> {
  success: true;
  data: T;
  meta: ApiMeta;
}

export interface ApiErrorBody {
  success: false;
  error: {
    code: string;
    message: string;
    details?: Array<{ field?: string; issue?: string }>;
  };
  meta?: ApiMeta;
}

export interface AuthUser {
  id: string;
  username: string;
  email: string;
  full_name: string;
  roles: string[];
  permissions: string[];
  token_version?: number;
  must_change_password?: boolean;
  password_changed_at?: string | null;
  scoped_warehouse_ids?: string[];
  has_global_warehouse_scope?: boolean;
  current_session_id?: string | null;
}

export interface UserSessionItem {
  id: string;
  device_label: string | null;
  user_agent: string | null;
  ip_address: string | null;
  remember_me: boolean;
  created_at: string;
  last_activity_at: string;
  expires_at: string;
  is_current: boolean;
}

export type ForcePasswordResetMode = "require_change" | "send_reset_link" | "both";
