import React from 'react';
import {AbsoluteFill,Composition,registerRoot,useCurrentFrame,interpolate} from 'remotion';
const Demo=()=>{const f=useCurrentFrame();const y=interpolate(f,[0,15],[22,0],{extrapolateRight:'clamp'});return <AbsoluteFill style={{backgroundColor:'#132117',color:'#c5fa8c',justifyContent:'center',alignItems:'center',fontFamily:'Arial',padding:24,textAlign:'center'}}><div style={{transform:'translateY('+y+'px)',fontSize:32,fontWeight:'bold'}}>APPLE DAPPLE</div><div style={{fontSize:20,marginTop:14,color:'#fff'}}>AI INFLUENCER STUDIO</div><div style={{fontSize:14,marginTop:22}}>Local video test · Fictional content</div></AbsoluteFill>};
registerRoot(()=> <Composition id="AppleDappleDemo" component={Demo} durationInFrames={45} fps={30} width={360} height={640}/>);
