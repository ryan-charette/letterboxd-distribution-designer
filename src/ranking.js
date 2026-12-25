import { observation, pairKey } from './preference-model.js';
export const DEFAULT_CONFIDENCE=90;
export const normalizeConfidence=value=>Number.isFinite(value)?Math.max(70,Math.min(99,value)):DEFAULT_CONFIDENCE;
export const sortFilms=films=>films.filter(film=>!film.removed).sort((a,b)=>b.mu-a.mu||a.title.localeCompare(b.title)||a.id.localeCompare(b.id));
const pct=x=>Math.round(x*1000)/10;
const SAMPLES=64;
// Common random numbers prevent confidence from changing merely on reload/skip.
function source(id){let seed=2166136261;for(const ch of id)seed=Math.imul(seed^ch.charCodeAt(0),16777619);seed=seed>>>0||1;return()=>{seed^=seed<<13;seed^=seed>>>17;seed^=seed<<5;return((seed>>>0)+0.5)/4294967296;};}
const sampleCache = new WeakMap();
function posteriorOrders(sorted) {
  if(sampleCache.has(sorted))return sampleCache.get(sorted);
  const sources=sorted.map(film=>source(film.id));
  const orders=[];
  for(let sample=0;sample<SAMPLES;sample++) {
    orders.push(Int32Array.from(sorted.map((film,index)=>({index,score:film.mu+Math.sqrt(film.variance)*Math.sqrt(-2*Math.log(sources[index]()))*Math.cos(2*Math.PI*sources[index]())})).sort((a,b)=>b.score-a.score).map(item=>item.index)));
  }
  sampleCache.set(sorted,orders);
  return orders;
}
function selectPair(sorted, history, count) {
  if (sorted.length < 2) return null;
  const played = new Map(), recent = new Map();
  history.forEach((match, i) => {
    const key = pairKey(match.aId, match.bId);
    if (!match.skipped) played.set(key, (played.get(key) || 0) + 1);
    recent.set(key, i);
  });

  // Gaussian entropy gain is 0.5 * log1p(weight * information * variance).
  // Its argument peaks at equal means for fixed variance, and that peak
  // increases with variance. Visit high variances first to prune safely.
  const candidates = [...sorted].sort((a, b) => b.variance - a.variance);
  const cooldown = Math.min(30, sorted.length * 2);
  let best = null, fallback = null;
  for (let i = 0; i < candidates.length - 1; i++) {
    const left = candidates[i];
    if (best && observation(left, left).information * 2 * left.variance <= best.score) break;
    for (let j = i + 1; j < candidates.length; j++) {
      const right = candidates[j];
      const variance = left.variance + right.variance;
      if (best && observation(left, {...right, mu: left.mu}).information * variance <= best.score) break;
      const raw = observation(left, right).information * variance;
      if (best && raw <= best.score) continue;
      const key = pairKey(left.id, right.id);
      const score = raw / Math.sqrt(1 + (played.get(key) || 0));
      const age = history.length - (recent.get(key) ?? -Infinity);
      if (age >= cooldown) {
        if (!best || score > best.score) best = {left, right, score};
      } else if (!fallback || age > fallback.age) {
        // Tiny libraries can exhaust the window. Avoid immediately repeating a skip.
        fallback = {left, right, age};
      }
    }
  }
  const {left, right} = best || fallback;
  return count % 2 ? {left: right, right: left} : {left, right};
}
export function analyzeRanking(films, quotas, history=[], {presorted=false,confidenceLevel=DEFAULT_CONFIDENCE,budgetMinutes=60,includeTopFour=false}={}) {
  const sorted=presorted?films:sortFilms(films);
  const assignments=new Map(),tiers=[],tierAtRank=[];
  let cursor=0;
  for(const bucket of quotas){if(!bucket.quota)continue;const start=cursor;cursor+=bucket.quota;const index=tiers.length;tiers.push({...bucket,start,end:cursor});for(let i=start;i<cursor;i++){tierAtRank[i]=index;assignments.set(sorted[i].id,{rank:i+1,rating:bucket.rating,hits:0,topHits:0,positionHits:0,rankSum:0,starError:0,tierHits:new Uint16Array(quotas.filter(bin=>bin.quota).length),ranks:[]});}}
  for(const order of posteriorOrders(sorted)) {
    order.forEach((index,rank)=>{
      const assignment=assignments.get(sorted[index].id);
      assignment.tierHits[tierAtRank[rank]]++;
      assignment.ranks.push(rank+1);
      if(tierAtRank[rank]===tierAtRank[index])assignment.hits++;
      if(rank<4)assignment.topHits++;
      if(rank===index)assignment.positionHits++;
      assignment.rankSum+=rank+1;
      assignment.starError+=Math.abs(tiers[tierAtRank[rank]].rating-assignment.rating);
    });
  }
  const target=normalizeConfidence(confidenceLevel)/100;
  let expectedMisplacements=0;
  for(const assignment of assignments.values()) {
    assignment.tierProbabilities=tiers.map((tier,index)=>({rating:tier.rating,probability:assignment.tierHits[index]/SAMPLES}));
    assignment.ranks.sort((a,b)=>a-b);
    assignment.rankLow=assignment.ranks[Math.floor(.05*(SAMPLES-1))];
    assignment.rankHigh=assignment.ranks[Math.ceil(.95*(SAMPLES-1))];
    assignment.probability=assignment.hits/SAMPLES;
    assignment.confidence=pct(assignment.probability);
    assignment.topFourProbability=assignment.topHits/SAMPLES;
    assignment.topFourConfidence=pct(assignment.topFourProbability);
    assignment.positionConfidence=pct(assignment.positionHits/SAMPLES);
    assignment.expectedRank=Math.round(assignment.rankSum/SAMPLES*10)/10;
    assignment.expectedStarError=assignment.starError/SAMPLES;
    assignment.confirmed=assignment.probability>=target;
    expectedMisplacements+=1-assignment.probability;
    for(const key of ['hits','topHits','positionHits','rankSum','starError','tierHits','ranks'])delete assignment[key];
  }
  for(const tier of tiers){tier.expectedMisplacements=sorted.slice(tier.start,tier.end).reduce((sum,film)=>sum+1-assignments.get(film.id).probability,0);tier.progress=pct(1-tier.expectedMisplacements/tier.quota);tier.finalized=tier.progress>=target*100;}
  const top=sorted.slice(0,4);
  const expectedTopFourMissing=top.reduce((sum,film)=>sum+1-assignments.get(film.id).topFourProbability,0);
  const topFourConfidence=top.length?pct(1-expectedTopFourMissing/top.length):100;
  const count=history.filter(match=>!match.skipped).length;
  const confidence=sorted.length?pct(1-expectedMisplacements/sorted.length):0;
  const expectedStarError=sorted.length?[...assignments.values()].reduce((sum,a)=>sum+a.expectedStarError,0)/sorted.length:0;
  const budget=Math.max(1,Math.round((Number.isFinite(budgetMinutes)?Math.max(5,Math.min(180,budgetMinutes)):60)*20));
  const targetReached=sorted.length>0&&1-expectedMisplacements/sorted.length>=target&&(!includeTopFour||expectedTopFourMissing<=top.length*(1-target));
  const budgetReached=count>=budget;
  const nextPair=targetReached||budgetReached?null:selectPair(sorted,history,count);
  const stage=budgetReached?'Time budget reached. Export your current ranking or increase the budget.':targetReached?'Your model accuracy targets are reached. Results are ready to export.':`Refining the ranking. About ${Math.round(expectedMisplacements)} films may be in a different tier under the model.`;
  return {includeTopFour,sorted,quotas,assignments,tiers,confidence,confidenceLevel:target*100,expectedMisplacements,expectedStarError,expectedTopFourMissing,topFourConfidence,topFourFinal:topFourConfidence>=target*100,topFourCount:top.length,confirmedCount:sorted.filter(film=>assignments.get(film.id).confirmed).length,nextPair,stage,targetReached,budgetReached,comparisonCount:count,comparisonBudget:budget,remainingMinutes:Math.max(0,(budget-count)/20)};
}
