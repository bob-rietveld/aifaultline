import * as React from 'react';
export interface SignupProps {
  heading?: string;
  description?: string;
  onSubmit?: (e: React.FormEvent) => void;
  /** Status line under the form */
  message?: string;
  style?: React.CSSProperties;
}
export function Signup(props: SignupProps): JSX.Element;
