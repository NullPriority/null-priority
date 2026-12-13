import { around, polar, tau, type Point, type Brush } from "./atelier";

import { patina } from "./sky";
function reliquary(b:Brush){
  const {c,at,stroke,oval,shape,grad,haze,ring,shore,centre,rnd,j,one,spin}=b;
  const tile=94;
  for(let i=-1;i<19;i++)for(let k=-1;k<12;k++){
    const x=i*tile+(k%2)*tile/2,y=k*tile,crack=3+rnd(8);
    const slab:Point[]=[[x+3,y+7],[x+crack,y+1],[x+tile-crack,y+2],[x+tile-2,y+7],[x+tile-3,y+tile-6],[x+tile-9,y+tile-2],[x+crack,y+tile-2],[x+2,y+tile-crack]];
    shape(slab,grad(x,y,x+31,y+tile,one(["#223b41","#293e42","#273b47"]),"#182832","#0f1a24"),"#081323",2.5);
    stroke(slab.slice(0,4),"#a3bfa871",1.28);
    if(rnd()>.6)stroke([[x+23,y+2],[x+27,y+13],[x+18,y+20],[x+39,y+40]],"#060c1794",2.15);
  }
  centre(()=>{
    haze(0,0,341,"#058b7d",.27);
    spin(12,()=>{
      shape([[76,-4],[188,-28],[269,0],[183,28],[76,4]],grad(100,-20,237,32,"#1f2d30","#304845","#081720"),"#4a6e60",2.1);
      stroke([[105,-4],[180,-21],[248,0],[189,-8],[106,4]],"#9db6979d",1.2);
    });
    for(const r of [90,96,237,246,269,279]){
      ring(0,2,r,"#051722",4);
      ring(0,0,r,"#9da386",1.7);
    }
    spin(72,i=>{
      const reach=i%6===0?273:265;
      stroke([[251,0],[reach,0]],i%6?"#667963":"#57d7bb",i%6?1:3.1);
    });
  },.46);
  // A pointed carved-arch arcade with an unlit recess behind each rib.
  shore((side,edge)=>{
    for(let i=0;i<5;i++){
      const y=i*236+35;
      at(edge(y)+11,y,-.14,()=>{
        const arch=(w:number,h:number,fill:string|CanvasGradient,line:string|CanvasGradient,weight:number)=>{
          c.beginPath();c.moveTo(-w,h*.55);c.lineTo(-w,-h*.48);
          c.quadraticCurveTo(-w*.71,-h*.77,0,-h);c.quadraticCurveTo(w*.71,-h*.77,w,-h*.48);
          c.lineTo(w,h*.55);c.closePath();c.fillStyle=fill;c.fill();c.strokeStyle=line;c.lineWidth=weight;c.stroke();
        };
        arch(78,131,"#111a25","#060e18",19);
        arch(72,126,grad(-65,-20,60,20,"#223340","#52716b","#364547","#52756a"),"#788d75",2.4);
        arch(56,106,"#111728","#12252d",10);
        arch(49,101,grad(-17,-92,12,66,"#061520","#152a30","#06101c"),"#97a487",2.5);
        for(const s of [-1,1]){
          const x=61*s;
          c.fillStyle=grad(x-12,0,x+12,0,"#131924","#536663","#b0aa8a","#485256","#121724");
          c.fillRect(x-11,-50,22,154);
          for(const v of [-49,-39,55,61,73])oval(x,v,17,4,"#46545a","#90916e",1.2);
          stroke([[9*s,-75],[29*s,-47],[27*s,-19],[10*s,-41]],"#618c74",2.8);
          stroke([[22*s,-24],[24*s,38],[15*s,47]],"#55706a",1.7);
        }
        for(let n=0;n<3;n++){
          const x=n*8;
          stroke([[-56-x,77+n*8],[52+x,77+n*8]],"#111721",8.4);
          stroke([[-56-x,74+n*8],[52+x,74+n*8]],"#83795e",2.1);
        }
        haze(0,-6,61,"#01bd98",.48);
        b.gem(0,-31,8,"#43ddc1");
        shape([[-15,31],[0,25],[15,31],[21,62],[-21,62]],grad(-19,30,15,27,"#18272b","#7f8978","#253736"));
        oval(0,27,21,6,"#163735","#84a090",2);
        haze(1,19,31,"#40f1cd",.78);
        oval(0,19,6,9,"#b2ffdf");
      });
    }
  });
  c.save(); c.globalCompositeOperation="screen";
  for(let i=0;i<65;i++)haze(rnd(1600),652+j(246),83+rnd(165),"#4b8a72",.035);
  c.restore();
  patina(c,rnd,.41);
}

export function architecture(b: Brush) {
  const {
    world,
    p,
    pi,
    sin,
    cos,
    rnd,
    one,
    j,
    at,
    stroke,
    shape,
    oval,
    ring,
    grad,
    haze,
    gem,
    spin,
    centre,
    shore,
    c,
  } = b;
  if (world === "clock" || world === "library") return study(b);
  const rose = world === "rose",
    crypt = world === "crypt";
  const glass = ["#9b447d", "#d5557b", "#ffbd5e", "#1e758e", "#686ec5", "#682e70"];
  if(crypt)return reliquary(b);
  if (world === "dune") {
    for (let k = 0; k < 187; k++) {
      const y = k * 6;
      const line = Array.from({ length: 138 }, (_, i): Point => [
        i * 12,
        y + 17 * sin(i * 0.12 - y * 0.003) + 27 * cos(i * 0.039 + y * 0.014),
      ]);
      stroke(line, k % 7 === 0 ? "#eab1663c" : "#ffc06e14", k % 7 === 0 ? 3 : 1.9);
      stroke(
        line.map(([u, v]) => [u, v + 3]),
        "#2e19233d",
        1.4,
      );
    }
    centre(() => {
      ring(0, 0, 203, p.edge, 6);
      spin(24, (i) =>
        shape(
          [
            [194, -6],
            [i % 2 ? 248 : 288, 0],
            [194, 6],
          ],
          p.edge + "81",
          p.edge,
          1,
        ),
      );
      spin(4, (i) => {
        shape(
          [
            [0, -188],
            [177, 0],
            [0, 0],
          ],
          i % 2 ? "#347b76" : "#844e2f",
          p.edge,
          1.6,
        );
      });
      oval(0, 0, 105, 105, p.dark, p.edge, 3);
    }, 0.52);
  } else {
    const tile = rose ? 79 : 93;
    for (let i = -1; i < 23; i++)
      for (let n = -1; n < 14; n++) {
        const u = tile * i + ((n % 2) * tile) / 2,
          v = tile * n;
        if (rose) {
          const pane = around(4, (_, a) => polar(u, v, tile / 2, a));
          shape(pane, one(glass) + "29", p.edge + "29", 2.5);
          oval(u, v, 5, 5, p.edge + "64");
        } else {
          c.fillStyle = grad(u, v, u + 18, v + tile, p.dark + "54", p.tile + "a3", p.dark + "66");
          c.fillRect(u, v, tile - 1.8, tile - 1.8);
          stroke(
            [
              [u, v + tile - 2],
              [u, v],
              [u + tile - 2, v],
            ],
            p.edge + "42",
            1.2,
          );
          if (rnd() > 0.7)
            stroke(
              [
                [u, v + 7],
                [u + 14, v + 19],
                [u + 13, v + 25],
                [u + 41, v + 38],
              ],
              "#08111d7f",
              2.8,
            );
        }
      }
    centre(
      () => {
        if (rose) {
          spin(12, (i) => {
            shape(
              [
                [72, 0],
                [142, -31],
                [185, 0],
                [142, 31],
              ],
              glass[i % 6],
              p.edge,
              2,
            );
            ring(217, 0, 46, p.glint, 3);
            oval(217, 0, 29, 29, glass[(i + 2) % 6]);
          });
          ring(0, 0, 276, p.edge, 9);
          ring(0, 0, 291, p.glint, 2);
        } else {
          spin(8, () => {
            shape(
              [
                [64, 0],
                [174, -46],
                [265, 0],
                [174, 46],
              ],
              "#0a222d",
              p.edge,
              2,
            );
            stroke(
              [
                [98, 0],
                [241, 0],
              ],
              p.fire,
              2,
            );
          });
          ring(0, 0, 226, p.edge, 4);
          spin(48, (i) =>
            stroke(
              [
                [232, 0],
                [i % 6 === 0 ? 265 : 246, 0],
              ],
              p.glint,
              1.25,
            ),
          );
        }
      },
      rose ? 0.36 : 0.27,
    );
  }
  shore((sign, x) => {
    for (let n = -1; n < 7; n++) {
      const y = 80 + n * 178,
        u = x(y);
      at(u, y, -0.139, () => {
        if (rose || crypt) {
          const frame: Point[] = [
            [0, -94],
            [28, -65],
            [53, -29],
            [53, 73],
            [0, 95],
            [-53, 73],
            [-53, -29],
            [-28, -65],
          ];
          shape(frame, crypt ? "#0f1826" : "#100c25", p.dark, 18);
          stroke(frame, p.edge + "a2", 4, true);
          if (rose) {
            for (let k = 0; k < 5; k++)
              for (let j = -1; j <= 1; j++) {
                const v = k * 25 - 38;
                if (k === 0 && j) continue;
                shape(
                  around(4, (_, a) => polar(j * 29, v, 14, a)),
                  glass[(k * 7 + j + 7 * n + 14) % 6],
                  p.edge,
                  1.3,
                );
                haze(j * 29, v, 23, glass[(k * 7 + j + 7 * n + 14) % 6], 0.27);
              }
            at(0, 7, 0, () => {
              spin(10, (i) => {
                shape(
                  [
                    [0, 0],
                    [29, -10],
                    [44, 0],
                    [29, 10],
                  ],
                  glass[(i + 3) % 6],
                  p.glint,
                  1.6,
                );
              });
              gem(0, 0, 13, "#db554f");
            });
          } else {
            ring(0, -6, 35, p.fire + "a9", 2);
            shape(
              [
                [-25, -32],
                [-13, -44],
                [16, -44],
                [28, -29],
                [25, -6],
                [14, 3],
                [10, 21],
                [-11, 21],
                [-14, 3],
                [-26, -4],
              ],
              grad(-25, -15, 27, 1, "#586b72", "#c1c4ae", "#555d67"),
            );
            for (const s of [-1, 1]) {
              oval(s * 13, -13, 8, 11, "#062029");
              oval(s * 12, -11, 3, 5, p.fire);
              haze(s * 12, -11, 23, p.fire, 0.52);
            }
            shape(
              [
                [-4, 0],
                [0, -8],
                [4, 0],
              ],
              p.dark,
            );
            for (let i = -2; i <= 2; i++)
              stroke(
                [
                  [i * 4, 10],
                  [i * 4, 19],
                ],
                p.dark,
                1.4,
              );
            for (let k = 0; k < 4; k++)
              stroke(
                [
                  [-26, 32 + k * 9],
                  [28, 32 + k * 9],
                ],
                p.pale,
                3,
              );
          }
          gem(0, -87, 7, p.fire);
        } else {
          const h = 78;
          const frame: Point[] = [
            [0, -h],
            [-43, -49],
            [-38, h],
            [39, h],
            [43, -49],
          ];
          shape(frame, grad(-45, 0, 43, 0, p.dark, "#c98443", "#724635"), p.edge, 2.3);
          shape(
            [
              [0, -h],
              [43, -49],
              [0, -33],
              [-43, -49],
            ],
            "#fbb355",
            p.glint,
            1.6,
          );
          shape(
            [
              [0, -h],
              [43, -49],
              [0, -33],
            ],
            "#de7837",
          );
          for (let k = 0; k < 4; k++) {
            const v = -14 + k * 23;
            shape(
              [
                [-17, v],
                [0, v - 9],
                [17, v],
                [0, v + 6],
              ],
              p.dark,
              p.edge,
              1.3,
            );
            gem(0, v, 4, p.fire);
          }
          haze(0, -48, 37, "#ffbf64", 0.45);
        }
      });
    }
    for (let i = 0; i < 120; i++) {
      const y = rnd(1000),
        u = x(y) + j(76);
      if (i % 7 === 4) haze(u, y, 62, p.fire, 0.3);
      oval(u, y, 1.1, 1.4, p.glint);
    }
  });
}
function study(b: Brush) {
  const { p, c, world, rnd, j, one, pi, at, stroke, shape, oval, ring, grad, haze, gem, spin, centre, shore } = b;
  const archives = world === "library";
  if (archives) {
    for (let i = 0; i < 1250; i++) {
      const x = rnd(1600),
        y = rnd(1000);
      stroke(
        [
          [x, y],
          [x + rnd(110), y + j(1)],
        ],
        i % 3 ? "#a577541a" : "#1d0b154a",
        1.3,
      );
    }
    // The seal is blind-tooled into a worn book jacket. Light glances
    // across raised leather and only the unapplied edges retain gold.
    at(800,538,.082,()=>{
      c.fillStyle="#0b0916b0";c.fillRect(-414,-310,842,666);
      c.fillStyle=grad(-420,-322,390,300,"#362029","#4a2822","#291920","#432320");
      c.fillRect(-419,-326,838,652);
      c.fillStyle=grad(-418,0,-359,0,"#593d30","#24151a","#945538","#4c291e","#241719");
      c.fillRect(-418,-324,57,648);
      for(let y=-254;y<=280;y+=85){
        c.fillStyle=grad(0,y,0,y+23,"#110c13","#653c25","#ca935f","#4e2419","#130d17");
        c.fillRect(-418,y,57,21);
      }
      for (const i of [0, 10, 31, 36]) {
        const w=399-i,h=308-i;
        stroke([[-w,-h],[w,-h],[w,h],[-w,h]],i===31?"#c19049a8":"#d7ab6387",i===10?4:1.14,true);
      }
      for (const sx of [-1,1]) for (const sy of [-1,1]) at(sx*380,sy*290,0,()=>{
        const mount:Point[]=[[10,8],[-121,8],[-109,-11],[-61,-17],[-37,-34],[-21,-82],[-12,-105],[11,-114]];
        shape(mount,grad(-99,-56,-14,-5,"#5f392a","#c4965e","#664329","#d2a162"),"#130f13",3.2);
        stroke(mount.slice(1,-1),"#e6c383",1.5);
        for(const [x,y] of [[-7,-7],[-8,-65],[-76,-7]])oval(x,y,4.2,4.2,"#bd955c","#362016",1.4);
        for(let i=0;i<4;i++){
          c.beginPath();c.arc(-97,-92,68+i*7,.04,1.50); c.lineWidth=i%3?1:3;
          c.strokeStyle=i%2?"#935124":"#f9bc6e";c.stroke();
        }
        gem(-32,-28,10,"#41786d");
      },sx,sy);
      for(let k=0;k<126;k++){
        const x=j(354),y=j(274);
        stroke([[x,y],[x+j(15),y+j(5)]],"#d0835629",.6+rnd(.75));
      }
    });
    centre(() => {
      spin(8, () => {
        ring(120, 0, 94, p.edge, 2);
        ring(120, 0, 98, p.edge, 1);
      });
      ring(0, 0, 76, p.edge, 4);
    }, 0.36);
  } else {
    // Detents, chamfered openings and brass ribs beside the escapement.
    c.fillStyle=grad(0,0,1400,720,"#1a1216","#3c2927","#1c1b23","#41302b");
    c.fillRect(0,0,1600,1000);
    for(let index=0;index<19;index++){
      const x=rnd(1600),y=rnd(1000),r=45+rnd(130);
      ring(x,y,r,"#090b1747",7);
      ring(x,y+1,r-3.2,"#cf915b47",1.4);
    }
    centre(()=>{
      const gild=grad(-290,-320,162,195,"#43221a","#c38d54","#e9c189","#8d522b","#6d3d21","#d19852");
      for(const r of [113,136,180,200,247,271,289]){
        ring(1,4,r,"#0f0c12",r===271?24:10);
        ring(0,0,r,gild,r===271?21:4);
        ring(0,-2,r,"#fff6b0",.78);
      }
      spin(60,i=>{
        stroke([[200,0],[i%5?224:244,0]],i%5?"#d39852":"#ffe499",i%5?2:5);
        if(!(i%5)){
          gem(272,0,9,"#87543e");
          stroke([[291,0],[329,0]],"#ffc370",2);
        }
      });
      spin(12,()=>{
        shape([[114,0],[145,-9],[180,0],[147,9]],gild,"#271817",2);
      });
    },.61);
  }
  patina(c,rnd,archives ? .43 : .35);
  shore((side, x) => {
    if (!archives) {
      const rails = Array.from({ length: 36 }, (_, i): Point => [x(i * 30) - 48, i * 30]);
      stroke(rails, "#130f14", 96);
      stroke(rails, p.edge + "77", 2);
      // Recessed barrel housings lie beneath the moving wheel train.
      for (let k = 0; k < 12; k++) {
        const y = k * 101 - 20;
        const u = x(y) - 25;
        const r = k % 2 ? 32 : 49;
        oval(u, y, r, r, grad(u - r, y - r, u + r, y + r, "#36211d", "#a56635", "#483120"), p.dark, 3);
        oval(u, y, r * .76, r * .76, "#15101b", "#9c6f4b", 3);
        ring(u, y, r * .91, p.glint + "86", 2, -2.1, -0.3);
        haze(u, y, r + 30, p.fire, 0.12);
      }
      return;
    }
    for (let i = 0; i < 7; i++) {
      const y = i * 164,
        u = x(y);
      at(u, y, -0.14, () => {
        c.fillStyle = "#130d15";
        c.fillRect(-74, -18, 133, 177);
        c.fillStyle = grad(-62, 0, 71, 0, p.dark, p.edge, "#442413");
        c.fillRect(-72, -12, 142, 11);
        let v = 4;
        while (v < 145) {
          const h = 11 + rnd(17),
            w = 79 + rnd(45);
          c.fillStyle = grad(
            -42,
            v,
            -42,
            v + h,
            "#17131b",
            one(["#235353", "#852c26", "#74472a", "#4b3752", "#355454"]),
            "#1d1623",
          );
          c.fillRect(-52, v, w, h);
          for (const left of [-44, -38, w - 69, w - 64]) {
            c.fillStyle = p.edge + "ae";
            c.fillRect(left, v + 1, 1.5, h - 2);
          }
          shape(
            [
              [0, v + 2],
              [13, v + h * 0.5],
              [0, v + h - 2],
              [-13, v + h * 0.5],
            ],
            p.edge + "77",
          );
          v += h + 1;
        }
        if (i % 2) {
          oval(39, 36, 24, 22, p.dark, p.edge, 2);
          oval(39, 36, 15, 14, "#e4c498");
          haze(38, 27, 90, p.fire, 0.8);
          oval(39, 29, 6, 15, p.glint);
          oval(39, 33, 3, 9, "#fff4d1");
        }
      });
    }
  });
}
