@group(0) @binding(0) var signals: texture_2d<f32>;
@group(0) @binding(1) var smoothMap: sampler;
@vertex fn vertex(@builtin(vertex_index) v:u32) -> @builtin(position) vec4f {
    let p=array<vec2f,3>(vec2f(-1,-1),vec2f(3,-1),vec2f(-1,3));
    return vec4f(p[v],0,1);
}
@fragment fn fragment(@builtin(position) pos:vec4f) -> @location(0) vec4f {
    let uv=pos.xy/vec2f(1440,960);
    let color=textureSample(signals,smoothMap,uv);
    let levels=floor(color.a*8.0)/8.0;
    let alpha=mix(color.a,levels,0.45);
    return vec4f(color.rgb*alpha,alpha);
}
