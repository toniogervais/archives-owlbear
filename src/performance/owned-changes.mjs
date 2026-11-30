// An SDK local-item event contains all extensions' items, including each clock tick.
// Only our public marker, appearance and native pose can affect this reconciler.
export function ownedChangeGuard(key){
 let previous=null;
 return {
  changed(items){
   const signature=JSON.stringify(items.filter(i=>i.metadata?.[key]?.id===i.id).map(i=>[
    i.id,i.type,i.position,i.scale,i.rotation,i.locked,i.visible,i.layer,i.name,
    i.image,i.grid,i.text,i.metadata[key],i.lastModifiedUserId
   ]));
   if(signature===previous)return false;previous=signature;return true;
  },
  reset(){previous=null;}
 };
}
