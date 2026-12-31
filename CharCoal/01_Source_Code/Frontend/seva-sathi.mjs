// Local Vite development only. Never serve this helper through a tunnel.
import { readFile } from "node:fs/promises";
import { homedir } from "node:os";
import { join } from "node:path";
import { randomUUID } from "node:crypto";

const ORIGINS = new Set(["localhost:5173", "127.0.0.1:5173", "[::1]:5173"]);
const LOCAL = new Set(["127.0.0.1", "::1", "::ffff:127.0.0.1"]);
const base = "/api/sarvam/";
const runtime = "https://apps.sarvam.ai/api/app-runtime/";
const widgetURL = "https://cdn.jsdelivr.net/npm/@sarvam/voice-agents-embed@1.0.0";
const settings = async () => JSON.parse(await readFile(
  join(homedir(), ".nyaya-setu", "seva-sathi.json"), "utf8"));
const validId = v => typeof v === "string" && /^[a-zA-Z0-9_-]{1,160}$/.test(v);
const validPath = v => typeof v === "string" && /^[a-zA-Z0-9_-]+(?:\/[a-zA-Z0-9_-]+)*\/?$/.test(v);
const configured = c => c && [c.appId, c.orgId, c.workspaceId].every(validId)
  && typeof c.apiKey === "string" && /^[!-~]{8,1024}$/.test(c.apiKey)
  && validPath(c.sessionPath) && ["GET","POST"].includes(c.sessionMethod);

function panel(c, id, lang) {
  const label = { en:"Begin call", hi:"कॉल शुरू करें", mr:"कॉल सुरू करा" }[lang];
  return `<!doctype html><html lang="${lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Seva Sathi</title>
<style>body{margin:0;font:1rem/1.55 system-ui,sans-serif;color:#10231c;background:white}
aside{padding:22px 20px}strong{font-size:1.28rem;color:#0a5c43}
p{margin:6px 0;color:#475a52}#err{padding:16px;color:#9d2119}</style></head>
<body><aside><strong>Seva Sathi · सेवा साथी</strong>
<p lang="hi">“मुझे एक शिकायत दर्ज करनी है।”</p>
<p lang="mr">“माझ्या तक्रारीची स्थिती काय आहे?”</p>
<p>“I want to report a water leak.”</p></aside>
<div id="err" role="alert" hidden>Voice service unavailable. Please close and retry.<br>
सेवा नहीं खुली। दोबारा कोशिश करें।<br>सेवा सुरू झाली नाही. पुन्हा प्रयत्न करा.</div>
<script src="${widgetURL}" onerror="document.getElementById('err').hidden=false"></script>
<sarvam-widget session-endpoint="${base}${id}/" app-id="${c.appId}" org-id="${c.orgId}"
 workspace-id="${c.workspaceId}" user-id="${id}" button-text="${label}" interaction-type="call"></sarvam-widget>
<script>if(!customElements.get("sarvam-widget"))setTimeout(()=>{if(!customElements.get("sarvam-widget"))document.getElementById('err').hidden=false},10000)</script>
</body></html>`;
}

export function localVoice({ load=settings, send=fetch }={}) {
  const sessions = new Map();
  let starts = [];
  return async (req, res, next) => {
    const path = (req.url || "").split("?")[0];
    if (!path.startsWith(base)) return next();
    res.setHeader("Cache-Control","private, no-store");
    res.setHeader("X-Content-Type-Options","nosniff");
    res.setHeader("X-Frame-Options","SAMEORIGIN");
    res.setHeader("Referrer-Policy","no-referrer");
    const reply=(code, msg, type="text/plain; charset=utf-8") => {
      res.writeHead(code,{"Content-Type":type}); res.end(msg);
    };
    const host=req.headers.host;
    if (!LOCAL.has(req.socket.remoteAddress) || !ORIGINS.has(host)
        || req.headers["sec-fetch-site"]!=="same-origin"
        || (req.headers.origin && req.headers.origin!=="http://"+host)
        || req.headers.forwarded || req.headers["x-forwarded-for"] || req.headers["cf-ray"])
      return reply(403,"Local browser only");
    const now=Date.now();
    for (const [key, s] of sessions) if(s.until<=now) sessions.delete(key);
    starts=starts.filter(t=>now-t<60000);
    if (starts.length>=5) return reply(429,"Please wait one minute before trying again.");
    try {
      const c=await load().catch(()=>null);
      if(!configured(c)) return reply(503,"Voice setup incomplete. Check local Sarvam settings. / सेवा उपलब्ध नहीं है। / सेवा उपलब्ध नाही.");
      if(path===base+"panel") {
        if(req.method!=="GET" || req.headers["sec-fetch-dest"]!=="iframe") return reply(403,"Open the Call page.");
        if(sessions.size>=25) return reply(429,"Please try later.");
        const id=randomUUID();
        const lang=new URL(req.url,"http://localhost").searchParams.get("lang");
        sessions.set(id,{until:now+5*60000, target:[c.orgId,c.workspaceId,c.appId].join("/")});
        return reply(200,panel(c,id,["hi","mr"].includes(lang)?lang:"en"),"text/html; charset=utf-8");
      }
      const [id,...rest]=path.slice(base.length).split("/");
      const s=sessions.get(id);
      if(!s || s.target!==[c.orgId,c.workspaceId,c.appId].join("/")) return reply(403,"Reopen the voice panel.");
      if(rest.join("/")!==c.sessionPath || req.method!==c.sessionMethod)
        return reply(404,"Check the widget session path and method.");
      const body=[];
      let bytes=0;
      for await (const part of req) {
        bytes+=part.length;
        if(bytes>16384) return reply(413,"Request too large");
        body.push(part);
      }
      if(!sessions.delete(id) || s.until<=Date.now()) return reply(403,"Reopen the voice panel.");
      if(starts.length>=5) return reply(429,"Please wait one minute before trying again.");
      starts.push(Date.now());
      const url=new URL(runtime+c.sessionPath);
      url.search=new URL(req.url,"http://localhost").search;
      // The agent version of the phone calls; else Sarvam takes the latest saved one, deployed or not.
      if(Number.isInteger(c.appVersion)) url.searchParams.set("version",String(c.appVersion));
      const headers={"X-API-Key":c.apiKey,Accept:"application/json"};
      if(bytes) headers["Content-Type"]=req.headers["content-type"]||"application/json";
      const response=await send(url,{method:c.sessionMethod,headers,
        body:bytes?Buffer.concat(body):undefined,redirect:"error",signal:AbortSignal.timeout(12000)});
      if(!response.ok) return reply(response.status,"Voice session unavailable. Close the panel and try again.");
      const result=await response.text();
      if(!result || result.includes(c.apiKey)) return reply(502,"Invalid voice session");
      const type=response.headers.get("content-type")||"application/json";
      return reply(200,result,type.startsWith("text/plain")?"text/plain; charset=utf-8":"application/json");
    } catch {
      if(!res.headersSent) reply(502,"Unable to start a voice session.");
    }
  };
}

export function sevaSathi() {
  return {name:"nyaya-seva-sathi-local",apply:"serve",
    configureServer(server) { server.middlewares.use(localVoice()); }};
}
