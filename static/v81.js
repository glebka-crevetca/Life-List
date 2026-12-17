'use strict';
// All navigation entries now have a distinct vector icon.
Object.assign(icons8,{
  wellbeing:'M20.8 8.6c0 4.4-8.8 10.3-8.8 10.3S3.2 13 3.2 8.6a4.8 4.8 0 0 1 8.8-2.5 4.8 4.8 0 0 1 8.8 2.5M3.5 11h5l2-3 3 6 2-3h5',
  notes:'M4 3h11l5 5v13H4zM15 3v5h5M8 12h8M8 15h8M8 18h5',
  memories:'M3 5h18v14H3zM7 9a2 2 0 1 0 0 .1M3 17l6-5 4 4 3-3 5 5',
  dates:'M5 5h14v16H5zM5 9h14M9 3v4M15 3v4M12 11l1.2 2.5 2.8.4-2 2 .5 2.8-2.5-1.3-2.5 1.3.5-2.8-2-2 2.8-.4z',
  study:'M2 9l10-5 10 5-10 5zM6 11v5c3 3 9 3 12 0v-5M22 9v7',
  blog:'M4 3h16v18H4zM8 7h8M8 11h3M8 15h8M8 18h5M14 10l3 2-3 2z',
  recipes:'M5 3v6a3 3 0 0 0 6 0V3M8 3v18M17 3c-3 3-3 7-3 9h4V3zM18 12v9',
  media:'M3 5h18v14H3zM8 5v14M16 5v14M3 10h5M16 10h5M3 14h5M16 14h5M10 9l4 3-4 3z',
  wishlist:'M12 21S3 15 3 8.5C3 3 9 2 12 7c3-5 9-4 9 1.5C21 15 12 21 12 21Z',
  collections:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  stats:'M3 3v18h18M7 17v-4M12 17V9M17 17V5',
  assistant:'M12 2l2.7 7.3L22 12l-7.3 2.7L12 22l-2.7-7.3L2 12l7.3-2.7zM19 2v4M17 4h4',
  automations:'M13 2L4 13h7l-1 9 10-13h-8z',
  attachments:'M8 13l7-7a4 4 0 0 1 6 6l-9 9a6 6 0 0 1-8-8l9-9M8 13a2 2 0 0 0 3 3l7-7',
  settings:'M10 3h4l.8 3 2 .9 2.8-.9 2 3.5-2.1 2.1v1l2.1 2.1-2 3.5-2.8-.9-2 .9-.8 3h-4l-.8-3-2-.9-2.8.9-2-3.5L4.5 13v-1L2.4 9.9l2-3.5 2.8.9 2-.9zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6',
  polls:'M3 3h18v18H3zM7 16v-4M12 16V7M17 16V9',ideas:'M8 15c0-2-4-3-4-7a8 8 0 0 1 16 0c0 4-4 5-4 7M8 17h8M10 20h4'
});
// Preserve the actual scroll containers across the existing full-page renderer.
let scroll81={owner:'',top:0,nav:0};
let originalRender81=render;
render=function(){
  const prev=$('.sidebar'),prevNav=$('.sidebar nav');
  if(me&&prev){scroll81={owner:me.id,top:prev.scrollTop,nav:prevNav?.scrollTop||0}}
  originalRender81();
  if(me&&scroll81.owner===me.id){
    const side=$('.sidebar'),nav=$('.sidebar nav');
    if(side){side.scrollTop=scroll81.top;if(nav)nav.scrollTop=scroll81.nav}
  }
};
const hero81=hero;hero=function(title,desc){const h=hero81(title,desc);let e=h.querySelector('.eyebrow');if(e)e.textContent='LIFE LIST / v0.8.1';return h};

// Rule builder with human-readable triggers and examples.
const sources81=[['study','Учёба и языки'],['books','Книги'],['blog','Блог'],['recipes','Рецепты'],['tasks','Задачи'],['wishlist','Вишлист']];
const sourceName81=k=>sources81.find(s=>s[0]===k)?.[1]||'Раздел не выбран';
const ruleText81=d=>`Когда ${d.trigger==='done'?'запись завершена':'запись создана или сохранена'} в разделе «${sourceName81(d.source)}»${d.category?' (категория: '+d.category+')':''}, ${d.action==='shopping'?'добавить ингредиенты в общий список покупок':'создать связанную личную задачу'}.`;
const presets81=[
  ['Учебные задачи','Учёба и языки → личная задача',{source:'study',trigger:'create',action:'task'}],
  ['Отзыв на книгу','Завершённая книга → личная задача',{source:'books',trigger:'done',action:'task'}],
  ['Покупки по рецепту','Рецепт → общий список покупок',{source:'recipes',trigger:'create',action:'shopping'}],
  ['Подготовка публикации','Идея блога → личная задача',{source:'blog',trigger:'create',action:'task'}]
];
function ruleForm81(r=null,preset=null){
  const v=r?.data||preset?.[2]||{},name=input(r?.title||preset?.[0]||'','text',{required:true,maxlength:200}),source=select(sources81,v.source||'study'),trigger=select([['create','При создании или сохранении'],['done','Когда запись завершена']],v.trigger||'create'),action=select([['task','Создать связанную личную задачу'],['shopping','Добавить ингредиенты в общий список покупок']],v.action||'task'),category=input(v.category||'','text',{placeholder:'Все категории, если пусто',maxlength:80}),enabled=el('input',{type:'checkbox',checked:v.enabled!==false}),preview=txt('','rule-preview81');
  function draft(){return{...v,source:source.value,trigger:trigger.value,action:action.value,category:category.value.trim(),enabled:enabled.checked}}
  function update(){let opt=action.querySelector('option[value="shopping"]');opt.disabled=source.value!=='recipes';if(opt.disabled&&action.value==='shopping')action.value='task';preview.textContent=ruleText81(draft())}
  [source,trigger,action,category,enabled].forEach(e=>e.addEventListener('input',update));update();
  form3(r?'Изменить правило':'Создать правило',[field('Название правила',name),div('rule-step81',el('h3',{},'1. Когда срабатывает'),field('Личный раздел',source),field('Событие',trigger),field('Только категория (необязательно, точное совпадение)',category)),div('rule-step81',el('h3',{},'2. Что сделать'),field('Действие',action),txt('Для списка покупок ингредиенты указываются в рецепте — по одному на строку.')),div('rule-step81',el('h3',{},'3. Проверка'),preview,field('Правило включено',enabled),txt('После сохранения правило будет проверять новые изменения. Старые записи можно обработать вручную.'))],d=>safe(async()=>{await api('/v8/objects'+(r?'/'+r.id:''),r?'PUT':'POST',{kind:'rule',scope:'personal',title:name.value,data:draft(),version:r?.version});closeDialog(d);await refresh();render();toast('Правило сохранено')}));
}
function runRules81(r=null){
  if(!confirm(r?'Применить это правило к существующим личным записям?':'Применить все включённые правила к существующим личным записям?'))return;
  safe(async()=>{let result=await api(r?'/v81/rules/'+r.id+'/run':'/v8/automate','POST');await refresh();render();toast('Создано записей: '+result.created)});
}
function automation81(c){
  let rows=objects8('rule','personal');
  c.append(hero('Автоматизации','Настрой действия, которые Life List выполнит за тебя при сохранении личных записей.'),card('Как это работает',div('steps81',...['Выбери событие','Настрой действие','Включи правило'].map((x,i)=>div('step81',el('span',{},String(i+1)),el('strong',{},x)))),txt('Например: после добавления учебного материала автоматически создаётся связанная задача. Повторное срабатывание для той же записи не создаёт копию. Правила не меняют исходные записи.'),div('row',btn('+ Создать правило',()=>ruleForm81()),btn('Применить включённые правила',()=>runRules81(),'ghost',!rows.some(r=>r.data.enabled)))),card('Готовые примеры',div('grid rule-presets81',...presets81.map(p=>div('rule-preset81',el('h3',{},p[0]),txt(p[1]),btn('Настроить',()=>ruleForm81(null,p),'ghost'))))),card('Мои правила',txt(rows.length?rows.filter(r=>r.data.enabled).length+' включено · '+rows.length+' всего':'Правил пока нет. Выберите пример или создайте своё.'),...rows.map(r=>div('record rule-record81',div('row between',el('h3',{},r.title),pill(r.data.enabled?'Включено':'Выключено')),txt(ruleText81(r.data),'note'),div('row',btn(r.data.enabled?'Выключить':'Включить',()=>run8(()=>api('/v8/objects/'+r.id,'PUT',{kind:'rule',scope:r.scope,title:r.title,version:r.version,data:{...r.data,enabled:!r.data.enabled}})),'secondary'),btn('Настроить',()=>ruleForm81(r),'ghost'),btn('Применить сейчас',()=>runRules81(r),'ghost',!r.data.enabled),btn('Удалить',()=>{if(confirm('Удалить правило? Созданные им записи останутся.'))run8(()=>api('/v8/objects/'+r.id,'DELETE'))},'danger'))))));
}
const generic81=generic;generic=function(c,k){if(k==='automations')automation81(c);else generic81(c,k)};

// Notification center: no permission prompt until user explicitly opts in.
let n81={prefs:null,notices:[],devices:[],unread:0,publicKey:null,pushAvailable:false},notifyOwner81=null,notifyBusy81=false;
async function notificationState81(){
  if(!me)return;
  let owner=me.id;let result=await api('/v81/notifications');
  if(me?.id===owner){n81=result;notifyOwner81=owner;updateBadge81()}
}
function updateBadge81(){
  let count=n81.unread||0;document.querySelectorAll('.notifyBadge81').forEach(e=>{e.textContent='🔔 Уведомления'+(count?' · '+count:'')});
}
function urlKey81(s){return Uint8Array.from(atob(s.replace(/-/g,'+').replace(/_/g,'/')+'='.repeat((4-s.length%4)%4)),c=>c.charCodeAt(0))}
async function registration81(){
  if(!window.isSecureContext||!('serviceWorker'in navigator)||!('PushManager'in window)||!('Notification'in window))throw Error('Для Web Push нужен поддерживаемый браузер и HTTPS (или localhost). На iPhone установите Life List на экран «Домой».');
  let reg=await navigator.serviceWorker.register('/sw.js');
  if(!reg.active){reg=await Promise.race([navigator.serviceWorker.ready,new Promise((_,reject)=>setTimeout(()=>reject(Error('Service Worker ещё не готов. Обновите страницу и попробуйте снова.')),8000))])}
  return reg;
}
function settingsNotifications81(){
  safe(async()=>{
    await notificationState81();
    let p={...n81.prefs},time=input(p.reminder_time,'time'),start=input(p.quiet_start,'time'),end=input(p.quiet_end,'time'),tz=input(p.timezone||Intl.DateTimeFormat().resolvedOptions().timeZone),label=input(matchMedia('(max-width:800px)').matches?'Телефон':'Ноутбук / компьютер','text',{maxlength:80});
    const types=[['shared','Новые общие записи (только созданные другим участником)'],['events','События, важные даты и задачи с указанным временем'],['deadlines','Дедлайны задач и проектов'],['payments','Запланированные платежи'],['pet','Напоминание о питомце (не чаще раза в день)'],['private','Скрывать подробности на экране блокировки']];
    let deviceBox=div('stack'),d;
    const refreshPanel=async()=>{await notificationState81();drawDevices()};
    function drawDevices(){
      let perm='Notification'in window?Notification.permission:'не поддерживается';
      deviceBox.replaceChildren(txt('Разрешение браузера: '+({granted:'разрешено',denied:'запрещено',default:'не запрошено'}[perm]||perm)),n81.pushAvailable?div('stack',field('Название этого устройства',label),btn('Подключить это устройство',async()=>{
        try{
          if(!window.isSecureContext||!('Notification'in window))throw Error('На этом устройстве Web Push недоступен. Используйте HTTPS; на iPhone откройте установленную PWA.');
          // Permission must be requested directly in response to the click.
          if(await Notification.requestPermission()!=='granted')throw Error('Разрешение не получено. Проверьте настройки браузера.');
          let reg=await registration81(),sub=await reg.pushManager.getSubscription(),key=urlKey81(n81.publicKey);
          if(sub&&sub.options.applicationServerKey&&String(new Uint8Array(sub.options.applicationServerKey))!==String(key)){await sub.unsubscribe();sub=null}
          if(!sub)sub=await reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:key});
          let data={...sub.toJSON(),label:label.value||'Устройство'};
          try{await api('/v81/notifications/device','POST',data)}catch(e){await sub.unsubscribe();throw e}
          await refreshPanel();toast('Устройство подключено. Отправьте тестовое уведомление.');
        }catch(e){toast(e.message||'Не удалось подключить устройство')}
      }),btn('Отправить тест на это устройство',()=>safe(async()=>{let sub=await(await registration81()).pushManager.getSubscription();if(!sub)throw Error('Сначала подключите устройство');await api('/v81/notifications/test','POST',{endpoint:sub.endpoint});toast('Тест поставлен в очередь. Проверьте системные уведомления.')}),'ghost'),btn('Отключить подписку этого браузера',()=>safe(async()=>{let sub=await(await registration81()).pushManager.getSubscription();if(sub)await sub.unsubscribe();for(let x of n81.devices.filter(x=>x.current))await api('/v81/notifications/device/'+x.id,'DELETE');await refreshPanel()}),'ghost')):txt('В публичной демонстрации Web Push отключён. Центр уведомлений работает.'),div('row between',el('h3',{},'Подключённые устройства'),btn('Обновить статус',()=>safe(refreshPanel),'ghost')),...n81.devices.map(x=>div('record',el('strong',{},x.label+(x.current?' · этот вход':'')),txt(x.status),btn('Отключить',()=>safe(async()=>{await api('/v81/notifications/device/'+x.id,'DELETE');await refreshPanel()}),'ghost'))));
    }
    d=dialog('Настройки уведомлений',txt('Подключите телефон и ноутбук отдельно. Разрешения можно отозвать в любой момент.'),card('О чём напоминать',...types.map(([k,n])=>field(n,el('input',{type:'checkbox',checked:p[k],onchange:e=>p[k]=e.target.checked}))),field('Время для событий без времени и дедлайнов',time),field('Часовой пояс (например Europe/Moscow)',tz),btn('Часовой пояс устройства',()=>{tz.value=Intl.DateTimeFormat().resolvedOptions().timeZone},'ghost'),div('form-grid',field('Тихие часы: с',start),field('До',end)),txt('В тихие часы системные уведомления ждут до утра. Одинаковое время начала и окончания отключает тихие часы. События с временем напоминаются за 30 минут.'),btn('Сохранить параметры',()=>safe(async()=>{await api('/v81/notifications/prefs','PUT',{...p,timezone:tz.value,reminder_time:time.value,quiet_start:start.value,quiet_end:end.value});await refreshPanel();toast('Настройки сохранены')}))),card('Системные уведомления',deviceBox),txt('Для доставки при закрытой вкладке сервер должен работать, а браузер и ОС — разрешать уведомления. На бесплатном Render доставка в фоне не гарантируется.'));
    drawDevices();
  })
}
function notices81(){
  safe(async()=>{
    await notificationState81();
    const d=dialog('Уведомления',div('row',btn('Настроить',()=>{closeDialog(d);settingsNotifications81()}),btn('Прочитать все',()=>safe(async()=>{await api('/v81/notifications/read','POST');closeDialog(d);notices81()}),'ghost'),btn('Обновить',()=>{closeDialog(d);notices81()},'ghost')),n81.notices.length?div('stack',...n81.notices.map(x=>div('record notice81',div('row between',el('strong',{},x.title),!x.read?pill('Новое'):null),txt(x.body,'note'),txt(new Date(x.created*1000).toLocaleString('ru-RU')),btn('Открыть раздел',()=>{closeDialog(d);openNotificationRoute81(x.route)},'ghost')))):empty('Новых уведомлений пока нет.'),el('details',{},el('summary',{},'История общих действий (v0.8)'),...(extra.activity||[]).filter(a=>a.owner!==me.id).slice(0,20).map(a=>txt(a.name+' · '+a.action+' · '+a.title))));
  });
}
function openNotificationRoute81(k){if(!me)return;let supported=sections.some(s=>s[0]===k);if(supported){if(k==='dates')scope8='personal';go(k)}else go('home')}
notices4=notices81;
const previousSettings81=settings;settings=function(c){previousSettings81(c);c.append(card('Уведомления на устройствах',txt('Web Push, события, питомец, совместные записи и тихие часы.'),div('row',btn('Настроить уведомления',settingsNotifications81),btn('Центр уведомлений',notices81,'ghost'))))};
mobileMenu6=function(){let d=dialog('Разделы',...grouped8(true),btn('Уведомления',()=>{closeDialog(d);notices81()},'ghost notifyBadge81'),v4state.developer?btn('Разработчик',()=>{closeDialog(d);developer4()},'ghost'):null,btn('Закрыть',()=>closeDialog(d),'ghost'));d.querySelectorAll('.navgroup8 button').forEach(b=>b.addEventListener('click',()=>{if(d.open)closeDialog(d)}));updateBadge81()};
const navRender81=render;render=function(){navRender81();if(!me)return;if(notifyOwner81!==me.id){n81={unread:0};notifyOwner81=null}document.querySelectorAll('.desktopActions6 button').forEach(b=>{if(b.textContent==='Уведомления')b.classList.add('notifyBadge81')});updateBadge81();if(notifyOwner81!==me.id&&!notifyBusy81)pollNotice81()};
async function pollNotice81(){if(!me||notifyBusy81||!navigator.onLine)return;notifyBusy81=true;try{await notificationState81()}catch{}finally{notifyBusy81=false}}
setInterval(pollNotice81,30000);
navigator.serviceWorker?.addEventListener('message',e=>{if(e.data?.type==='lifelist-notification'&&me){openNotificationRoute81(e.data.route);pollNotice81()}});
let initialNotice81=new URL(location.href).searchParams.get('notice');
if(initialNotice81){history.replaceState(null,'',location.pathname);let retries=0;let interval=setInterval(()=>{if(me){clearInterval(interval);openNotificationRoute81(initialNotice81)}else if(++retries>90)clearInterval(interval)},500)}
