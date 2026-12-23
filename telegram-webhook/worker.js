// Telegram instant /twenty responder — deploy as a Cloudflare Worker.
// Secrets: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, WEBHOOK_SECRET
const BATCH_URL = "https://raw.githubusercontent.com/shikhakumari22363636-cmyk/viral-keyword-bot/main/latest_batch.json";
const stop = new Set("a an the and or but of in on at to for from by with as is are was were be been being this that these those it its his her their our your who what when where why how while after before during amid over under into about than then new latest today watch video videos viral clip clips news breaking update updates report reports reported trending trend tap know more read full story stories shows show seen caught camera footage shocking internet social media netizens react reactions online goes gone takes take gets get has have had can could would should will may might also just very much most some many all one two three not no yes up out off him them she he they we you i inshorts reuters bbc cnn ndtv live exclusive".split(" "));
function shortTopic(title) {
  let s=String(title||"").replace(/\s*\|\s*(?:Tap to know more|To watch the video|This is Humanity).*$/i,"").replace(/\s+-\s+[^-]{2,80}$/,"").replace(/\s*\|\s*[^|]+$/,"").trim();
  const words=s.match(/[\p{L}\p{N}]+(?:['’][\p{L}\p{N}]+)?/gu)||[];
  const meaningful=words.filter(w=>!stop.has(w.toLowerCase())&&(w.length>1||/[^\x00-\x7F]/.test(w)));
  return (meaningful.length?meaningful:words).slice(0,5).join(" ");
}
function similar(a,b) {
  const x=new Set(a.toLocaleLowerCase().split(/\s+/).filter(Boolean)),y=new Set(b.toLocaleLowerCase().split(/\s+/).filter(Boolean));
  if(!x.size||!y.size)return false;
  let shared=0;for(const w of x)if(y.has(w))shared++;
  return (2*shared)/(x.size+y.size)>=0.86;
}
async function telegram(env,method,data) {
  return fetch("https://api.telegram.org/bot"+env.TELEGRAM_BOT_TOKEN+"/"+method,{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify(data)});
}
export default {
  async fetch(request,env) {
    if(request.method!=="POST")return new Response("Telegram webhook ready",{status:200});
    if(!env.TELEGRAM_BOT_TOKEN||!env.TELEGRAM_CHAT_ID||!env.WEBHOOK_SECRET)return new Response("Missing secrets",{status:500});
    if(request.headers.get("X-Telegram-Bot-Api-Secret-Token")!==env.WEBHOOK_SECRET)return new Response("Forbidden",{status:403});
    let update;try{update=await request.json()}catch{return new Response("Bad JSON",{status:400})}
    const msg=update.message;if(!msg||String(msg.chat?.id)!==String(env.TELEGRAM_CHAT_ID))return new Response("OK");
    const command=(msg.text||"").trim().split(/\s+/)[0].split("@")[0].toLowerCase();
    if(command!=="/twenty"&&command!=="/20")return new Response("OK");
    try{
      const r=await fetch(BATCH_URL,{headers:{"cache-control":"no-cache"}});
      if(!r.ok)throw new Error("News batch unavailable: "+r.status);
      const data=await r.json();
      const items=Array.isArray(data.items)?data.items:[];
      const topics=[];
      for(const item of items.sort((a,b)=>String(b.published||"").localeCompare(String(a.published||"")))){
        const t=shortTopic(item.keyword);
        if(t&&!topics.some(old=>similar(old,t)))topics.push(t);
        if(topics.length>=20)break;
      }
      const message=topics.length?topics.map((t,i)=>(i+1)+". "+t).join("\n\n"):"No saved keywords yet. Wait for the next news collection.";
      await telegram(env,"sendMessage",{chat_id:env.TELEGRAM_CHAT_ID,text:message});
    }catch(e){
      await telegram(env,"sendMessage",{chat_id:env.TELEGRAM_CHAT_ID,text:"Could not load saved keywords. Please try again later."});
      console.error(e);
    }
    return new Response("OK");
  }
};
