const tg = window.Telegram?.WebApp;
tg?.ready(); tg?.expand();
const initData = tg?.initData || "";
alert("Telegram initData: " + (initData ? "ЕСТЬ" : "НЕТ"));
const headers = {"X-Telegram-Init-Data": initData};
let isAdmin = false, products = [], reviews = [], seller = "";
const $ = id => document.getElementById(id);
function toast(msg){const el=$("toast");el.textContent=msg;el.classList.add("show");setTimeout(()=>el.classList.remove("show"),2600)}
async function api(url, options={}) {
  const response = await fetch(url,{...options,headers:{...headers,...(options.headers||{})}});
  let data={};try{data=await response.json()}catch{}
  if(!response.ok) throw new Error(data.detail || "Не удалось выполнить запрос.");
  return data;
}
function safe(s){return String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}
function showTab(name){
  document.querySelectorAll(".tab").forEach(b=>b.classList.toggle("active",b.dataset.tab===name));
  document.querySelectorAll(".page").forEach(p=>p.classList.toggle("active",p.id===name));
}
document.querySelectorAll(".tab").forEach(b=>b.addEventListener("click",()=>showTab(b.dataset.tab)));
function openProduct(product){
  $("detailImage").src=product.image;
  $("detailTitle").textContent=product.title;
  $("detailDescription").textContent=product.description;
  $("detailBuy").onclick=()=>contactSeller();
  $("detailOverlay").classList.remove("hidden");
}
function contactSeller(){
  if(seller){tg?.openTelegramLink(`https://t.me/${seller}`)}
  else toast("Продавец пока не настроен.");
}
$("closeDetail").addEventListener("click",()=>$("detailOverlay").classList.add("hidden"));
$("detailOverlay").addEventListener("click",e=>{if(e.target.id==="detailOverlay")$("detailOverlay").classList.add("hidden")});
function renderProducts(){
  $("productCount").textContent=products.length?`${products.length} шт.`:"";
  $("products").innerHTML=products.length?products.map(p=>`
    <article class="product" data-open-product="${p.id}">
      <img src="${safe(p.image)}" alt="${safe(p.title)}">
      <div class="product-body"><h3>${safe(p.title)}</h3>
      <button class="buy" data-open-product="${p.id}">Подробнее</button></div>
    </article>`).join(""):`<div class="empty">Пока товаров нет. Загляни позже!</div>`;
  document.querySelectorAll("[data-open-product]").forEach(el=>el.addEventListener("click",()=>{
    const product=products.find(p=>p.id===Number(el.dataset.openProduct));if(product)openProduct(product);
  }));
  if(isAdmin) $("adminProducts").innerHTML=products.map(p=>`<div class="admin-row"><span>${safe(p.title)}</span><button class="danger" data-del-product="${p.id}">Удалить</button></div>`).join("") || '<div class="empty">Товаров пока нет.</div>';
  document.querySelectorAll("[data-del-product]").forEach(b=>b.addEventListener("click",async()=>{if(!confirm("Удалить товар?"))return;try{await api(`/api/products/${b.dataset.delProduct}`,{method:"DELETE"});await loadProducts();toast("Товар удалён.")}catch(e){toast(e.message)}}));
}
function renderReviews(){
  $("reviewsList").innerHTML=reviews.length?reviews.map(r=>`<article class="review"><div class="review-top"><div><strong>${safe(r.display_name)}</strong><br><small>${new Date(r.created_at*1000).toLocaleDateString("ru-RU")}</small></div></div><p>${safe(r.text)}</p></article>`).join(""):'<div class="empty">Отзывов пока нет. Будь первым!</div>';
  if(isAdmin) $("adminReviews").innerHTML=reviews.map(r=>`<div class="admin-row"><span>${safe(r.display_name)}: ${safe(r.text.slice(0,65))}</span><button class="danger" data-del-review="${r.id}">Удалить</button></div>`).join("") || '<div class="empty">Отзывов пока нет.</div>';
  document.querySelectorAll("[data-del-review]").forEach(b=>b.addEventListener("click",async()=>{if(!confirm("Удалить отзыв?"))return;try{await api(`/api/reviews/${b.dataset.delReview}`,{method:"DELETE"});await loadReviews();toast("Отзыв удалён.")}catch(e){toast(e.message)}}));
}
async function loadProducts(){products=await api("/api/products");renderProducts()}
async function loadReviews(){reviews=await api("/api/reviews");renderReviews()}
$("sendReview").addEventListener("click",async()=>{
  const text=$("reviewText").value.trim();if(!initData){toast("Открой Mini App через Telegram, чтобы оставить отзыв.");return}
  try{await api("/api/reviews",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({text})});$("reviewText").value="";await loadReviews();toast("Спасибо за отзыв!")}
  catch(e){toast(e.message)}
});
$("addProduct").addEventListener("click",async()=>{
  const title=$("newTitle").value.trim(), description=$("newDescription").value.trim(), photo=$("newPhoto").files[0];
  if(!title||!description||!photo){toast("Заполни название, описание и выбери фото.");return}
  const form=new FormData();form.append("title",title);form.append("description",description);form.append("photo",photo);
  try{await api("/api/products",{method:"POST",body:form});$("newTitle").value="";$("newDescription").value="";$("newPhoto").value="";await loadProducts();toast("Товар опубликован!")}
  catch(e){toast(e.message)}
});

async function init(){
  try{
    const config=await api("/api/config");
    seller=(config.seller_username||"").replace(/^@/,"");

    if(initData){
      try{
        const user=await api("/api/admin-check");
        alert("Проверка администратора: " + JSON.stringify(user));
        isAdmin=!!user.admin;
      }catch(e){
        alert("Ошибка проверки: " + e.message);
      }
    }

    if(isAdmin){
      $("adminTab").classList.remove("hidden");
    }

    await Promise.all([loadProducts(),loadReviews()]);
  }catch(e){
    $("products").innerHTML=`<div class="empty">${safe(e.message)}</div>`;
  }
}
init();

