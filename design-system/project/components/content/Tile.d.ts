import * as React from 'react';
export interface TileProps {
  /** Uppercase label */
  label: React.ReactNode;
  /** Big tabular number */
  value: React.ReactNode;
  /** One line of context under the number */
  context?: React.ReactNode;
  style?: React.CSSProperties;
}
export function Tile(props: TileProps): JSX.Element;
export interface TileRowProps { children: React.ReactNode; style?: React.CSSProperties; }
export function TileRow(props: TileRowProps): JSX.Element;
