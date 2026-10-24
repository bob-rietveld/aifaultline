import * as React from 'react';
/**
 * @startingPoint section="Content" subtitle="Linked question card in an auto-fit grid" viewport="700x420"
 */
export interface CardProps {
  /** A question or page name, 650 weight */
  title: React.ReactNode;
  /** One answer sentence, ink-2 */
  description?: React.ReactNode;
  /** Muted count line, e.g. "26 documented positions" */
  meta?: React.ReactNode;
  /** Extra footer content, e.g. a StanceBar */
  children?: React.ReactNode;
  href?: string;
  onClick?: (e: React.MouseEvent) => void;
  style?: React.CSSProperties;
}
export function Card(props: CardProps): JSX.Element;
export interface CardGridProps { children: React.ReactNode; /** min column px, default 280 */ min?: number; style?: React.CSSProperties; }
export function CardGrid(props: CardGridProps): JSX.Element;
