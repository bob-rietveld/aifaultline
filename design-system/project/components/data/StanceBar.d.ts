import * as React from 'react';
export interface StanceBarProps {
  agree?: number; mixed?: number; disagree?: number;
  /** Show "of N coded" after the legend */
  total?: number;
  /** Labeled legend under the bar (default true). Never hide it where the bar is the only stance signal. */
  legend?: boolean;
  style?: React.CSSProperties;
}
/** Proportional stacked bar of documented positions with a numeric legend. */
export function StanceBar(props: StanceBarProps): JSX.Element;
