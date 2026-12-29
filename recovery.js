// Recover only homepage navigations. Orders and account requests never pass through this handler.
self.addEventListener('activate',event=>event.waitUntil(self.clients.claim()))
self.addEventListener('fetch',event=>{
 const req=event.request,url=new URL(req.url)
 if(req.method!=='GET'||req.mode!=='navigate'||url.origin!==self.location.origin||url.pathname!=='/')return
 event.respondWith(openShop(req))
})
async function openShop(req){
 try{
  const response=await fetch(req)
  if(![502,503,504].includes(response.status))return response
 }catch{}
 return Response.redirect('https://stocksense-launch.onrender.com/',302)
}
