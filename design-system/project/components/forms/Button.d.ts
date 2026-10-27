import * as React from 'react';
/**
 * @startingPoint section="Forms" subtitle="Primary submit and quiet secondary button" viewport="700x260"
 */
export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  /** primary = solid accent (Subscribe, Search); secondary = surface + grid border (Show more) */
  variant?: 'primary' | 'secondary';
  disabled?: boolean;
  children: React.ReactNode;
  style?: React.CSSProperties;
}
export function Button(props: ButtonProps): JSX.Element;
