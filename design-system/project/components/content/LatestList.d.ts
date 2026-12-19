import * as React from 'react';
export interface LatestListProps {
  /** meta = "venue · year" or "outlet · YYYY-MM-DD" */
  items: Array<{ title: React.ReactNode; href?: string; meta?: React.ReactNode }>;
  style?: React.CSSProperties;
}
export function LatestList(props: LatestListProps): JSX.Element;
