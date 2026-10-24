import * as React from 'react';
export type Stance = 'agree' | 'lean_agree' | 'mixed' | 'lean_disagree' | 'disagree' | 'unknown';
/** Solid = agree/mixed/disagree, outline = leans, dashed = unknown. */
export interface StanceBadgeProps {
  stance?: Stance;
  /** Override the label, e.g. a count: <StanceBadge stance="agree">12</StanceBadge> */
  children?: React.ReactNode;
  style?: React.CSSProperties;
}
export function StanceBadge(props: StanceBadgeProps): JSX.Element;
