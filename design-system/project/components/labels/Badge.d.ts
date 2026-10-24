import * as React from 'react';
export interface BadgeProps {
  /** accent = theme/topic tag (soft blue fill); gray = source, status, caveats (outline) */
  variant?: 'accent' | 'gray';
  children: React.ReactNode;
  style?: React.CSSProperties;
}
export function Badge(props: BadgeProps): JSX.Element;
