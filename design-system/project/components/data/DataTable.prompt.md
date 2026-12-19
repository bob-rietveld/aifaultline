Horizontally scrollable, ruled table for databases and the state-of-the-debate summary.
```jsx
<DataTable columns={[{key:'claim',label:'Claim'},{key:'pos',label:'Documented positions'},{key:'n',label:'Coded',nowrap:true,muted:true}]} rows={rows} />
```
- No zebra striping, no vertical rules. Put an explanatory muted note under any table with derived counts.
