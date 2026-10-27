import * as React from 'react';
export interface NoteProps { children: React.ReactNode; style?: React.CSSProperties; }
/** Boxed explanatory aside, e.g. "how to read this kind of study". */
export function Note(props: NoteProps): JSX.Element;
export interface BlockquoteProps { children: React.ReactNode; style?: React.CSSProperties; }
/** Quoted source text (letter text, abstracts) with a grid-coloured rule. */
export function Blockquote(props: BlockquoteProps): JSX.Element;
