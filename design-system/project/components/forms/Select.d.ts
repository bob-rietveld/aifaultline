import * as React from 'react';
export interface SelectProps extends React.SelectHTMLAttributes<HTMLSelectElement> {
  /** Accessible name */
  label?: string;
  options: Array<string | { value: string; label: string }>;
  style?: React.CSSProperties;
}
export function Select(props: SelectProps): JSX.Element;
