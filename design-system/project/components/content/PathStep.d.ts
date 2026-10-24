import * as React from 'react';
export interface PathStepProps {
  n: number;
  title: React.ReactNode;
  /** Why read this, one sentence */
  why?: React.ReactNode;
  /** Reading time in minutes */
  minutes?: number;
  /** Hidden under a disclosure */
  children?: React.ReactNode;
  style?: React.CSSProperties;
}
export function PathStep(props: PathStepProps): JSX.Element;
