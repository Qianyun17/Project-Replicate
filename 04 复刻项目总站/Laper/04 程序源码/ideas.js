export function bindIdeas({body,title,photo,save,open},{current,persist,readPhoto,saved,show,error}){
  let busy=false,composing=false,pending
  function matches(draft){
    return draft && draft.text===body.value && draft.name===title.value && draft.files.length===photo.files.length && draft.files.every((f,i)=>photo.files[i]===f)
  }
  async function submit(method){
    if(busy || composing || !current())return
    const text=body.value,name=title.value,files=Array.from(photo.files)
    if(!text.trim() && !name.trim())return error(Error('请输入标题或内容'))
    busy=save.disabled=open.disabled=true
    try{
      if(!matches(pending)){
        const images=[]
        for(const file of files){
          if(!current())return
          images.push(await readPhoto(file))
        }
        pending={text,name,files,row:{id:crypto.randomUUID(),name:name.trim()||Array.from(text.trim()).slice(0,15).join(''),body:text,...(images.length?{images}:{image:''})}}
      }
      if(!current())return
      if(!matches(pending))throw Error('内容或图片已变化，请重新保存')
      const {row}=pending
      await persist(row)
      if(!current())return
      if(matches(pending)){
        title.value=body.value=photo.value=''
        if(body.ownerDocument?.activeElement===save)body.focus()
      }
      pending=null
      saved(method,row)
    }catch(err){
      if(current())error(err)
    }finally{
      busy=save.disabled=open.disabled=false
    }
  }
  let justComposed=false
  for(const input of [body,title]){
    input.addEventListener('compositionstart',()=>{composing=true})
    input.addEventListener('compositionend',()=>{
      composing=false
      justComposed=true
      setTimeout(()=>{justComposed=false},0)
    })
    input.addEventListener('blur',()=>{composing=false})
  }
  body.addEventListener('keydown',ev=>{
    if(ev.target!==body || ev.key!=='Enter' || !ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.altKey ||
       composing || justComposed || ev.repeat || ev.isComposing || ev.keyCode===229)return
    ev.preventDefault()
    submit('shortcut')
  })
  save.addEventListener('click',()=>submit('button'))
  open.addEventListener('click',()=>{if(!busy && current())show()})
}
