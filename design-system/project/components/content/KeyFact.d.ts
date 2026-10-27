import * as React from 'react';
export interface KeyFactProps {
  /** e.g. "+14%" or "0.1–1.5 pp" */
  value: React.ReactNode;
  /** What the number measures, one line */
  what: React.ReactNode;
  /** Optional source line */
  source?: React.ReactNode;
  style?: React.CSSProperties;
}
export function KeyFact(props: KeyFactProps): JSX.Element;
export interface KeyFactsProps { children: React.ReactNode; style?: React.CSSProperties; }
export function KeyFacts(props: KeyFactsProps): JSX.Element;
