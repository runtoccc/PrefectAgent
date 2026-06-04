export type AuthUser = {
  id: string;
  email: string;
  role: string;
  is_verified: boolean;
  last_login_at: string | null;
  created_at: string;
  updated_at: string;
};

export type AuthTokens = {
  access_token: string;
  refresh_token: string;
  token_type: string;
  access_token_expires_in: number;
  refresh_token_expires_in: number;
};

export type AuthResponse = {
  user: AuthUser;
  tokens: AuthTokens;
};

export type LoginPayload = {
  email: string;
  password: string;
};

export type RegisterPayload = LoginPayload & {
  verification_code: string;
};

export type EmailCodePayload = {
  email: string;
};

export type EmailCodeResponse = {
  message: string;
  expire_seconds: number;
};

export type ResetPasswordPayload = {
  email: string;
  verification_code: string;
  new_password: string;
};

export type ActionMessageResponse = {
  message: string;
};

export type SendRegisterCodePayload = EmailCodePayload;
export type SendRegisterCodeResponse = EmailCodeResponse;
export type SendResetPasswordCodePayload = EmailCodePayload;
export type SendResetPasswordCodeResponse = EmailCodeResponse;

export type AuthPayload = LoginPayload | RegisterPayload;

export type AuthSession = {
  user: AuthUser;
  tokens: AuthTokens;
};
