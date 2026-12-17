import { createSlice, type PayloadAction } from '@reduxjs/toolkit'

export type AuthState = {
  username: string | null
  role: string | null
}

const initialState: AuthState = {
  username: null,
  role: null,
}

export const authSlice = createSlice({
  name: 'auth',
  initialState,
  reducers: {
    setSession(
      state,
      action: PayloadAction<{ username: string; role: string }>,
    ) {
      state.username = action.payload.username
      state.role = action.payload.role
    },
    clearSession(state) {
      state.username = null
      state.role = null
    },
  },
})

export const { setSession, clearSession } = authSlice.actions