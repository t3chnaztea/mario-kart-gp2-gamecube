// Rebuild the hardware-tested disc layout from the player's own file table.
export function retailContainer(base, table, banner, {memcard=false}={}) {
  const location=memcard?Math.ceil(base.size/512)*512:0x1e50fa00;
  const finalSize=memcard?Math.ceil((location+banner.length)/0x8000)*0x8000:0x1e518000;
  if(base.size>location || finalSize<location+banner.length) throw new Error('The banner overlaps the executable.');
  const fst = 0x51fc00, count = new DataView(table.buffer).getUint32(8);
  const expanded = new Uint8Array(0x48600);
  const words = new DataView(expanded.buffer);
  const end = count * 12, names = (count + 1) * 12;
  expanded.set(table.subarray(0, end));
  words.setUint32(8, count + 1);
  words.setUint32(end, table.length - end);
  words.setUint32(end + 4, 0x1e50f800);
  words.setUint32(end + 8, banner.length);
  expanded.set(table.subarray(end), names);
  expanded.set(new TextEncoder().encode('opening.bnr\0'), table.length + 12);
  const entries = expanded.slice(0,names);
  const entryWords = new DataView(entries.buffer);
  const filenames = [''];
  for (let i=1; i<=count; i++) {
    const at = names + (words.getUint32(i*12) & 0xffffff);
    const stop = expanded.indexOf(0,at);
    if (stop < at) throw new Error('Invalid disc filename.');
    filenames.push(String.fromCharCode(...expanded.subarray(at,stop)));
  }
  let strings = '\0';
  const offsets = new Map([['',0]]);
  for (const name of [...new Set(filenames)].sort((a,b)=>b.length-a.length || (a<b?-1:a>b?1:0))) {
    const suffix=name+'\0';
    let offset=strings.indexOf(suffix);
    if(offset<0){offset=strings.length; strings+=suffix;}
    offsets.set(name,offset);
  }
  filenames.forEach((name,i)=>entryWords.setUint32(i*12,(entries[i*12]<<24)|offsets.get(name)));
  entryWords.setUint32(end+4,location);
  const compact = new Blob([entries,Uint8Array.from(strings,c=>c.charCodeAt(0))]);
  const tail = new Uint8Array(finalSize-base.size);
  // Retain the earlier container's padding and table prefix at the end of the disc.
  if(!memcard) {
    tail.set(banner.subarray(base.size-0x1e50f800),0);
    tail.set(expanded.subarray(0,0x1e518000-0x1e511200),0x1e511200-base.size);
  }
  tail.set(banner,location-base.size);
  return new Blob([base.slice(0,0x428),new Uint8Array([0,4,134,0,0,4,134,0]),
    base.slice(0x430,fst),compact,base.slice(fst+compact.size),tail]);
}
