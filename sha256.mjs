// SPDX-License-Identifier: GPL-2.0-only
// Incremental SHA-256 so disc images never need one large ArrayBuffer.
const K = new Uint32Array([
  0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
  0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
  0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
  0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
  0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
  0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
  0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
  0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2,
]);
const rotr = (n, bits) => (n >>> bits) | (n << (32 - bits));
export class SHA256 {
  constructor() {
    this.h = new Uint32Array([0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19]);
    this.buffer = new Uint8Array(64);
    this.words = new Uint32Array(64);
    this.used = 0;
    this.bytes = 0;
    this.finished = false;
  }
  block(bytes, offset) {
    const w = this.words;
    for (let i = 0; i < 16; i++) {
      const p = offset + i * 4;
      w[i] = (bytes[p] << 24) | (bytes[p+1] << 16) | (bytes[p+2] << 8) | bytes[p+3];
    }
    for (let i = 16; i < 64; i++) {
      const x = w[i-15], y = w[i-2];
      w[i] = w[i-16] + (rotr(x,7) ^ rotr(x,18) ^ (x>>>3)) + w[i-7] + (rotr(y,17) ^ rotr(y,19) ^ (y>>>10));
    }
    let [a,b,c,d,e,f,g,h] = this.h;
    for (let i = 0; i < 64; i++) {
      const t1 = (h + (rotr(e,6) ^ rotr(e,11) ^ rotr(e,25)) + ((e&f) ^ (~e&g)) + K[i] + w[i]) | 0;
      const t2 = ((rotr(a,2) ^ rotr(a,13) ^ rotr(a,22)) + ((a&b) ^ (a&c) ^ (b&c))) | 0;
      h=g; g=f; f=e; e=(d+t1)|0; d=c; c=b; b=a; a=(t1+t2)|0;
    }
    for (const [i, value] of [a,b,c,d,e,f,g,h].entries()) this.h[i] += value;
  }
  update(bytes) {
    if (this.finished) throw new Error('Hash is already finished.');
    this.bytes += bytes.length;
    let offset = 0;
    if (this.used) {
      const n = Math.min(64 - this.used, bytes.length);
      this.buffer.set(bytes.subarray(0,n),this.used);
      this.used += n; offset += n;
      if (this.used === 64) { this.block(this.buffer,0); this.used=0; }
    }
    for (; offset + 64 <= bytes.length; offset += 64) this.block(bytes,offset);
    if (offset < bytes.length) {
      this.buffer.set(bytes.subarray(offset),0); this.used=bytes.length-offset;
    }
    return this;
  }
  hex() {
    if (this.finished) throw new Error('Hash is already finished.');
    const bits = this.bytes * 8;
    const tail = new Uint8Array(this.used < 56 ? 64 : 128);
    tail.set(this.buffer.subarray(0,this.used)); tail[this.used] = 0x80;
    const view = new DataView(tail.buffer);
    view.setUint32(tail.length-8,Math.floor(bits / 0x100000000));
    view.setUint32(tail.length-4,bits >>> 0);
    for (let i=0; i<tail.length; i+=64) this.block(tail,i);
    this.finished = true;
    return [...this.h].map(n=>n.toString(16).padStart(8,'0')).join('');
  }
}

export async function hashBlob(blob, progress = () => {}) {
  const hash = new SHA256();
  const chunk = 4 * 1024 * 1024;
  for (let at=0; at<blob.size; at+=chunk) {
    hash.update(new Uint8Array(await blob.slice(at,at+chunk).arrayBuffer()));
    progress(Math.min(at+chunk,blob.size) / blob.size);
  }
  return hash.hex();
}
