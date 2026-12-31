async function request(path,data){
  const lock=path!=="/revoke";
  if(lock)document.body.inert=true;
  try{
    const res=await fetch(path,{method:"POST",headers:{"Content-Type":"application/json","X-Desk":batch.session},body:JSON.stringify(data)});
    if(!res.ok)throw Error();
    return await res.json();
  }finally{if(lock)document.body.inert=false;}
}
