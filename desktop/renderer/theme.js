'use strict';

// 主进程和渲染进程共用相同的语义色表。
const annieTheme = (() => {
  const keys = 'canvas side panel text muted divider primary primary-hover on-primary control-border selected-bg'.split(' ');
  const palettes = {
    violet: ['鸢紫', 'FFFFFF F7F7FA FFFFFF 202128 646574 E7E7ED 6752CE 5643B6 FFFFFF 868795 F0EEFA',
      '16171D 101116 202127 F0EFF5 A5A6B3 30313B B6A7FF C9BEFF 19172D 818393 262534'],
    teal: ['松绿', 'FDFEFD EFF5F1 FFFFFF 182D2A 566C65 DFE8E4 087561 065C4C FFFFFF 75877F E5F0ED',
      '111C19 0D1613 192823 E8F4EE A3BBB2 293B36 71DEC4 92ECD7 082720 758F85 1B302A'],
    blue: ['冰蓝', 'F7F9FD F0F4FA FFFFFF 172032 5C697F E4E9F0 245EC8 174AA9 FFFFFF 78879D E2EAF8',
      '10151E 0E131B 192130 EAF0F8 A4B1C6 293345 91BCFF B1CFFF 0C1A32 8293AC 1D2634'],
  };
  const status = [
    '176649 E4F5EC 8F4B0B FFF2DE A52C41 FEEBF0',
    '89E6B4 15372C FFCE87 3D2C19 FFB5C0 44232E',
  ];
  function colors(name, dark) {
    const i = Number(dark);
    const values = palettes[name][i + 1].split(' ');
    const tokens = Object.fromEntries(keys.map((key, k) => [key, '#' + values[k]]));
    const names = ['ok-text','ok-bg','warn-text','warn-bg','err-text','err-bg'];
    status[i].split(' ').forEach((value, k) => { tokens[names[k]] = '#' + value; });
    const readingPaper = dark ? '#10151E' : '#F7F9FD';
    return { 'reading-paper': readingPaper, 'reading-ink': dark ? '#91BCFF' : '#245EC8',
      'reading-wash': dark ? '#1C2B44' : '#DFE8FA', 'reading-halo': dark ? '#0004' : '#33569220',
      'reading-button-text': dark ? '#10151E' : '#FFFFFF', ...tokens, menu: tokens.side, symbol: tokens.text, link: tokens.primary,
      'selected-text': tokens.text, 'panel-accent': tokens['selected-bg'],
      'disabled-bg': tokens['selected-bg'], 'disabled-text': tokens.muted,
      hover: 'color-mix(in srgb, var(--text) 6%, var(--side))',
      scroll: 'color-mix(in srgb, var(--text) 24%, var(--side))',
      shadow: dark ? '#0005' : '#1917371a', scrim: dark ? '#0008' : '#19173738' };
  }
  function normalize(p) {
    return {
      theme: ['system','light','dark'].includes(p.theme) ? p.theme : 'system',
      palette: Object.hasOwn(palettes, p.palette) ? p.palette : 'violet',
      fontScale: [0.92,1,1.1].includes(Number(p.fontScale)) ? Number(p.fontScale) : 1,
      reduceMotion: p.reduceMotion === true, panelPinned: p.panelPinned === true,
    };
  }
  return { palettes, colors, normalize };
})();
if (typeof module !== 'undefined') module.exports = annieTheme;
