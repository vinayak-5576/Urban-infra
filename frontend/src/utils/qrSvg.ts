/**
 * Minimal dependency-free QR Code generator (Byte mode, ECC Level L, Versions 1..6)
 * returning a 2D boolean module matrix for crisp inline SVG rendering offline.
 */

const GF_EXP = new Uint8Array(512);
const GF_LOG = new Uint8Array(256);
(() => {
  let x = 1;
  for (let i = 0; i < 255; i++) {
    GF_EXP[i] = x;
    GF_LOG[x] = i;
    x <<= 1;
    if (x & 0x100) x ^= 0x11d;
  }
  for (let i = 255; i < 512; i++) GF_EXP[i] = GF_EXP[i - 255];
})();

function gfMul(a: number, b: number): number {
  if (a === 0 || b === 0) return 0;
  return GF_EXP[GF_LOG[a] + GF_LOG[b]];
}

function rsGeneratorPoly(deg: number): number[] {
  let poly = [1];
  for (let i = 0; i < deg; i++) {
    const next = new Array(poly.length + 1).fill(0);
    const root = GF_EXP[i];
    for (let j = 0; j < poly.length; j++) {
      next[j] ^= poly[j];
      next[j + 1] ^= gfMul(poly[j], root);
    }
    poly = next;
  }
  return poly;
}

function rsEncode(data: number[], eccCount: number): number[] {
  const gen = rsGeneratorPoly(eccCount);
  const res = new Array(data.length + eccCount).fill(0);
  for (let i = 0; i < data.length; i++) res[i] = data[i];
  for (let i = 0; i < data.length; i++) {
    const coef = res[i];
    if (coef !== 0) {
      for (let j = 1; j < gen.length; j++) {
        res[i + j] ^= gfMul(gen[j], coef);
      }
    }
  }
  return res.slice(data.length);
}

// Versions 1..6 Level L specs: [size, totalDataCodewords, eccPerBlock, alignmentCenters]
const VERSIONS: { ver: number; size: number; dataCw: number; eccCw: number; align: number[] }[] = [
  { ver: 1, size: 21, dataCw: 19, eccCw: 7, align: [] },
  { ver: 2, size: 25, dataCw: 34, eccCw: 10, align: [6, 18] },
  { ver: 3, size: 29, dataCw: 55, eccCw: 15, align: [6, 22] },
  { ver: 4, size: 33, dataCw: 80, eccCw: 20, align: [6, 26] },
  { ver: 5, size: 37, dataCw: 108, eccCw: 26, align: [6, 30] },
  { ver: 6, size: 41, dataCw: 136, eccCw: 18, align: [6, 34] }, // v6-L uses 2 blocks of 68+18; keep <= 106 bytes in v1..5
];

function encodeByteCodewords(text: string): { codewords: number[]; spec: (typeof VERSIONS)[number] } {
  const bytes = Array.from(new TextEncoder().encode(text));
  const spec = VERSIONS.find((v) => v.ver <= 5 && bytes.length + 2 <= v.dataCw) || VERSIONS[4];
  const bits: number[] = [];
  const pushBits = (val: number, len: number) => {
    for (let i = len - 1; i >= 0; i--) bits.push((val >> i) & 1);
  };

  pushBits(0b0100, 4); // Byte mode
  pushBits(bytes.length, 8);
  for (const b of bytes) pushBits(b, 8);

  const maxBits = spec.dataCw * 8;
  pushBits(0, Math.min(4, maxBits - bits.length));
  while (bits.length % 8 !== 0) bits.push(0);

  const cw: number[] = [];
  for (let i = 0; i < bits.length; i += 8) {
    let byte = 0;
    for (let j = 0; j < 8; j++) byte = (byte << 1) | bits[i + j];
    cw.push(byte);
  }
  const padBytes = [0xec, 0x11];
  let pi = 0;
  while (cw.length < spec.dataCw) {
    cw.push(padBytes[pi % 2]);
    pi++;
  }
  const ecc = rsEncode(cw, spec.eccCw);
  return { codewords: [...cw, ...ecc], spec };
}

export function generateQrMatrix(text: string): boolean[][] {
  const { codewords, spec } = encodeByteCodewords(text);
  const n = spec.size;
  const grid: (boolean | null)[][] = Array.from({ length: n }, () => Array(n).fill(null));
  const reserved: boolean[][] = Array.from({ length: n }, () => Array(n).fill(false));

  const setMod = (r: number, c: number, val: boolean, lock = true) => {
    if (r >= 0 && r < n && c >= 0 && c < n) {
      grid[r][c] = val;
      if (lock) reserved[r][c] = true;
    }
  };

  const drawFinder = (r0: number, c0: number) => {
    for (let dr = -1; dr <= 7; dr++) {
      for (let dc = -1; dc <= 7; dc++) {
        const r = r0 + dr;
        const c = c0 + dc;
        if (r < 0 || r >= n || c < 0 || c >= n) continue;
        const inOuter = dr >= 0 && dr <= 6 && dc >= 0 && dc <= 6;
        const val =
          inOuter &&
          (dr === 0 || dr === 6 || dc === 0 || dc === 6 || (dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4));
        setMod(r, c, val);
      }
    }
  };

  drawFinder(0, 0);
  drawFinder(0, n - 7);
  drawFinder(n - 7, 0);

  // Timing patterns
  for (let i = 8; i < n - 8; i++) {
    setMod(6, i, i % 2 === 0);
    setMod(i, 6, i % 2 === 0);
  }

  // Alignment pattern (only 1 center at bottom-right for v2..5)
  if (spec.align.length >= 2) {
    const center = spec.align[1];
    for (let dr = -2; dr <= 2; dr++) {
      for (let dc = -2; dc <= 2; dc++) {
        const val = Math.abs(dr) === 2 || Math.abs(dc) === 2 || (dr === 0 && dc === 0);
        setMod(center + dr, center + dc, val);
      }
    }
  }

  // Reserve format info + dark module
  setMod(n - 8, 8, true);
  for (let i = 0; i < 9; i++) {
    if (i !== 6) {
      if (!reserved[8][i]) setMod(8, i, false);
      if (!reserved[i][8]) setMod(i, 8, false);
    }
  }
  for (let i = 0; i < 8; i++) {
    setMod(8, n - 1 - i, false);
    if (i < 7) setMod(n - 1 - i, 8, false);
  }

  // Data bit stream placement + Mask 0 ((r + c) % 2 === 0)
  const bitStream: number[] = [];
  for (const byte of codewords) {
    for (let b = 7; b >= 0; b--) bitStream.push((byte >> b) & 1);
  }

  let bitIdx = 0;
  let up = true;
  for (let col = n - 1; col >= 1; col -= 2) {
    if (col === 6) col--;
    for (let step = 0; step < n; step++) {
      const r = up ? n - 1 - step : step;
      for (let dc = 0; dc < 2; dc++) {
        const c = col - dc;
        if (!reserved[r][c]) {
          const rawBit = bitIdx < bitStream.length ? bitStream[bitIdx++] === 1 : false;
          const masked = (r + c) % 2 === 0 ? !rawBit : rawBit;
          grid[r][c] = masked;
        }
      }
    }
    up = !up;
  }

  // Precomputed 15-bit format string for ECC-L (01) + Mask 0 (000) -> 0x77c4
  const fmt = 0x77c4;
  for (let i = 0; i < 15; i++) {
    const bit = ((fmt >> (14 - i)) & 1) === 1;
    // Horizontal copy
    if (i < 6) grid[8][i] = bit;
    else if (i === 6) grid[8][7] = bit;
    else if (i === 7) grid[8][8] = bit;
    else grid[8][n - 15 + i] = bit;

    // Vertical copy
    if (i < 7) grid[n - 1 - i][8] = bit;
    else if (i === 7) grid[7][8] = bit;
    else grid[14 - i][8] = bit;
  }

  return grid.map((row) => row.map((cell) => Boolean(cell)));
}
