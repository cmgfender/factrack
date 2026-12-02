const {chromium}=require('playwright');const fs=require('fs');const path=require('path');
const K=path.resolve(__dirname,'..');
const jobs=[
 // [svg, png, w, h, transparent]
 ['logo/factrack-mark.svg','logo/png/factrack-mark-512.png',512,512,1],
 ['logo/factrack-mark.svg','logo/png/factrack-mark-1024.png',1024,1024,1],
 ['logo/factrack-glyph-signal.svg','logo/png/factrack-glyph-signal-512.png',512,412,1],
 ['logo/factrack-glyph-white.svg','logo/png/factrack-glyph-white-512.png',512,412,1],
 ['logo/factrack-lockup-light.svg','logo/png/factrack-lockup-light.png',null,128,1],
 ['logo/factrack-lockup-dark.svg','logo/png/factrack-lockup-dark.png',null,128,1],
 ['logo/factrack-wordmark-ink.svg','logo/png/factrack-wordmark-ink.png',null,120,1],
 ['logo/factrack-wordmark-white.svg','logo/png/factrack-wordmark-white.png',null,120,1],
 ['icons/app-icon.svg','icons/app-icon-1024.png',1024,1024,0],['icons/app-icon-dark.svg','icons/app-icon-dark-1024.png',1024,1024,0],['icons/app-icon-tinted.svg','icons/app-icon-tinted-1024.png',1024,1024,0],['logo/factrack-mark-dark.svg','logo/png/factrack-mark-dark-512.png',512,512,1],
 ['logo/factrack-mark.svg','web/apple-touch-icon.png',180,180,0,'icons/app-icon.svg'],
 ['logo/factrack-mark.svg','web/icon-512.png',512,512,1],
 ['logo/factrack-mark.svg','web/icon-192.png',192,192,1],
 ['web/favicon.svg','web/favicon-32.png',32,32,1],
 ['web/favicon.svg','web/favicon-16.png',16,16,1],
 ['web/favicon.svg','web/favicon-48.png',48,48,1],
 ['readme/header-light.svg','readme/header-light.png',1280,400,0],
 ['readme/header-dark.svg','readme/header-dark.png',1280,400,0],
 ['social/social-preview.svg','social/social-preview.png',1280,640,0],
];
const tv=[['back',0],['middle',1],['front',1],['flat',0]];
for(const [n,t] of tv){jobs.push([`tvos/layers/${n}.svg`,`tvos/png/app-icon-${n}@1x.png`,400,240,t]);jobs.push([`tvos/layers/${n}.svg`,`tvos/png/app-icon-${n}@2x.png`,800,480,t]);jobs.push([`tvos/layers/${n}.svg`,`tvos/png/app-store-${n}.png`,1280,768,t]);}
jobs.push(['tvos/top-shelf.svg','tvos/png/top-shelf@1x.png',1920,720,0],['tvos/top-shelf.svg','tvos/png/top-shelf@2x.png',3840,1440,0],['tvos/top-shelf-wide.svg','tvos/png/top-shelf-wide@1x.png',2320,720,0],['tvos/top-shelf-wide.svg','tvos/png/top-shelf-wide@2x.png',4640,1440,0]);
const font=fs.readFileSync(process.env.MANROPE_500||'Manrope-Medium.ttf').toString('base64');
(async()=>{const b=await chromium.launch();const p=await b.newPage();
for(let [src,out,w,h,tr,alt] of jobs){let svg=fs.readFileSync(path.join(K,alt||src),'utf8');
 const vb=svg.match(/viewBox="([^"]+)"/)[1].split(/\s+/).map(Number);if(!w)w=Math.round(h*vb[2]/vb[3]);
 svg=svg.replace(/^(<svg[^>]*?) width="\d+" height="\d+"/,'$1').replace('<svg ',`<svg width="${w}" height="${h}" preserveAspectRatio="xMidYMid meet" `);
 await p.setViewportSize({width:w,height:h});
 await p.setContent(`<style>@font-face{font-family:Manrope;src:url(data:font/ttf;base64,${font});font-weight:500}html,body{margin:0;background:transparent}svg{display:block}</style>${svg}`);
 await p.evaluate(()=>document.fonts.ready);
 fs.mkdirSync(path.dirname(path.join(K,out)),{recursive:true});
 await p.screenshot({path:path.join(K,out),omitBackground:!!tr,clip:{x:0,y:0,width:w,height:h}});}
await b.close();console.log('rendered',jobs.length)})();
