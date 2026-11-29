import { readFileSync } from 'node:fs';
const src = readFileSync(new URL('../../src/js/06-school-lists.js', import.meta.url), 'utf8');
const rab = [...src.matchAll(/\[\s*'([^']+)',\s*'/g)].map(m => m[1].toLowerCase());
const mk = (main, rabbit) => { const prog = {}; for (let i = 0; i < main; i++) prog['card:c' + i] = { m:true }; for (let i = 0; i < rabbit; i++) prog[rab[i]] = { m:true }; prog['card:wobbly'] = { m:true, wob:true }; return prog; };
const prizes = [{ at:1, text:'', given:false }, { at:75, text:'20 pounds or PS5 dualsense charging station', given:true }, { at:150, text:'PS5 game of your choice', given:false }, { at:242, text:'100 pounds', given:false }];
const sent = ['75|20 pounds or PS5 dualsense charging station', '1|', '150|PS5 game of your choice'];
const which = process.argv[2];
const twin = [{ at:150, text:'', given:false }, { at:150, text:'Cinema trip', given:false }];
const cases = { now:{ S:{ name:'Aaron', prog:mk(142, 24), prizes }, sent }, at150:{ S:{ name:'Aaron', prog:mk(150, 24), prizes }, sent:['75|20 pounds or PS5 dualsense charging station', '1|'] }, rabbitOnly:{ S:{ name:'Aaron', prog:mk(140, 30), prizes }, sent:['75|20 pounds or PS5 dualsense charging station', '1|'] },
  wobbleDip:{ S:{ name:'Aaron', prog:mk(149, 24), prizes }, sent:['75|20 pounds or PS5 dualsense charging station', '1|', '150|PS5 game of your choice'], leaderOnly:true },
  wobbleBack:{ S:{ name:'Aaron', prog:mk(150, 24), prizes }, sent:['75|20 pounds or PS5 dualsense charging station', '1|', '150|PS5 game of your choice'], leaderOnly:true },
  sameThreshold:{ S:{ name:'Aaron', prog:mk(150, 0), prizes:twin }, sent:[], leaderOnly:true },
  gameCountLower:{ S:{ name:'Aaron', prog:mk(150, 0), prizes }, sent:['75|20 pounds or PS5 dualsense charging station', '1|'], words:142, leaderOnly:true } };
console.log(JSON.stringify(cases[which]));
