import * as React from 'react';
export interface TextInputProps extends Omit<React.InputHTMLAttributes<HTMLInputElement>, 'size'> {
  /** nav = header search (15em); control = list filter row; large = search page / directory search */
  size?: 'nav' | 'control' | 'large';
  type?: string;
  /** Visible label above the field */
  label?: string;
  style?: React.CSSProperties;
}
export function TextInput(props: TextInputProps): JSX.Element;
