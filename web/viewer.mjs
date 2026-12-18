import * as T from 'three';
import { OrbitControls } from './examples/jsm/controls/OrbitControls.js';
import { GLTFLoader } from './examples/jsm/loaders/GLTFLoader.js';

const status = document.querySelector('#status');
const xyz = ([x,y,z]) => new T.Vector3(x,z,-y);
async function run(){
  const renderer = new T.WebGLRenderer({antialias:true});
  const canvas = renderer.domElement;
  document.body.prepend(canvas);
  renderer.setPixelRatio(Math.min(devicePixelRatio,2));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = T.PCFSoftShadowMap;
  renderer.toneMapping = T.ACESFilmicToneMapping;
  const scene = new T.Scene();
  scene.background = new T.Color(0xf2ece1);
  const camera = new T.PerspectiveCamera(62,1,.025,180);
  camera.rotation.order = 'YXZ';
  function resize(){
    camera.aspect = innerWidth/innerHeight;
    camera.updateProjectionMatrix();
    renderer.setSize(innerWidth,innerHeight);
  }
  resize();
  window.addEventListener('resize',resize);
  const [view,model] = await Promise.all([
    fetch('./view.json').then(r=>r.json()),new GLTFLoader().loadAsync('./model.glb')
  ]);
  const reset = ()=>{
    camera.position.copy(xyz(view.camera));
    camera.lookAt(xyz(view.target));
  };
  reset();
  document.querySelector('#reset').onclick=reset;
  document.querySelector('#full').onclick=async()=>{
    try {
      if(document.fullscreenElement) await document.exitFullscreen();
      else await document.documentElement.requestFullscreen();
    } catch {status.textContent='当前浏览器不支持全屏';}
  };
  document.onfullscreenchange=()=>{
    document.querySelector('#full').textContent=document.fullscreenElement?'退出全屏':'全屏';
  };
  scene.add(model.scene);
  const bounds = new T.Box3().setFromObject(model.scene);
  const blockers = [];
  model.scene.traverse(obj=>{
    if(!obj.isMesh)return;
    obj.castShadow=obj.receiveShadow=true;
    const box=new T.Box3().setFromObject(obj);
    if(box.max.y>camera.position.y-1.28 && box.min.y<camera.position.y+.09)
      blockers.push(box.expandByScalar(.14));
  });
  const center=bounds.getCenter(new T.Vector3());
  const radius=bounds.getSize(new T.Vector3()).length();
  scene.add(new T.HemisphereLight(0xfff8ed,0xe1c5a5,1.62));
  const sun=new T.DirectionalLight(0xffe2bc,3.25);
  sun.target.position.copy(center);
  sun.position.copy(center).add(new T.Vector3(-5,2.7,4).normalize().multiplyScalar(radius));
  sun.castShadow=true;
  const r=radius*.55;
  Object.assign(sun.shadow.camera,{left:-r,right:r,top:r,bottom:-r,near:radius*.001,far:radius*2});
  sun.shadow.camera.updateProjectionMatrix();
  sun.shadow.mapSize.set(2048,2048);
  sun.shadow.normalBias=radius*.0006;
  scene.add(sun,sun.target);
  const distance=camera.position.distanceTo(xyz(view.target));
  camera.near=Math.min(.025,radius*.0002,distance*.001);
  camera.far=Math.max(radius,distance)*30;
  camera.updateProjectionMatrix();
  const orbit=view.view==='orbit'||(view.view!=='walk'&&!bounds.containsPoint(camera.position));
  if(orbit){
    document.querySelector('#pad').style.display='none';
    const control=new OrbitControls(camera,canvas);
    control.target.copy(xyz(view.target));
    control.minDistance=Math.min(radius*.01,distance*.5);
    control.maxDistance=camera.far*.5;
    control.update();
    control.saveState();
    document.querySelector('#reset').onclick=()=>control.reset();
    renderer.setAnimationLoop(()=>renderer.render(scene,camera));
    status.textContent='拖动旋转 · 滚轮或双指缩放 · 右键平移';
    return;
  }
  const keys=new Set();
  window.onkeydown=e=>keys.add(e.code);
  window.onkeyup=e=>keys.delete(e.code);
  window.onblur=()=>keys.clear();
  for(const btn of document.querySelectorAll('[data-key]')){
    btn.onpointerdown=e=>{btn.setPointerCapture(e.pointerId);keys.add(btn.dataset.key);};
    btn.onlostpointercapture=()=>keys.delete(btn.dataset.key);
  }
  let drag;
  canvas.onpointerdown=e=>{
    canvas.setPointerCapture(e.pointerId);drag=[e.clientX,e.clientY];
  };
  canvas.onlostpointercapture=()=>drag=null;
  canvas.onpointermove=e=>{
    if(!drag)return;
    camera.rotation.y-=(e.clientX-drag[0])*.004;
    camera.rotation.x=T.MathUtils.clamp(camera.rotation.x-(e.clientY-drag[1])*.004,-1.48,1.48);
    drag=[e.clientX,e.clientY];
  };
  const down=(a,b)=>Number(keys.has(a)||keys.has(b));
  const clock=new T.Clock();
  const step=new T.Vector3(),axis=new T.Vector3(0,1,0);
  renderer.setAnimationLoop(()=>{
    step.set(down('ArrowRight','KeyD')-down('ArrowLeft','KeyA'),0,
             down('ArrowDown','KeyS')-down('ArrowUp','KeyW'));
    step.normalize().applyAxisAngle(axis,camera.rotation.y).multiplyScalar(Math.min(clock.getDelta(),.05)*1.65);
    const p=camera.position;
    for(const k of ['x','z']){
      const prev=p[k];
      p[k]+=step[k];
      if(p[k]<bounds.min[k]+.15||p[k]>bounds.max[k]-.15||
         blockers.some(b=>p.x>b.min.x&&p.x<b.max.x&&p.z>b.min.z&&p.z<b.max.z))p[k]=prev;
    }
    renderer.render(scene,camera);
  });
  status.textContent='拖动环顾 · 方向键或左下按钮移动';
}
run().catch(error=>{
  console.error(error);
  status.textContent='加载失败，请检查图形加速和本地网页服务';
});
