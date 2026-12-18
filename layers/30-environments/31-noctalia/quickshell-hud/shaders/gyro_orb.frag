#version 440

layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;

layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float uTime;
    float uSpeed;
    float uIntensity;
    float uAngle1;
    float uAngle2;
    float uAngle3;
    float uHover;
    vec4 uColorPrimary;
    vec4 uColorSecondary;
};

mat2 rot2(float a) {
    float c = cos(a);
    float s = sin(a);
    return mat2(c, -s, s, c);
}

// Cheap smooth 3D gyroid FBM for organic plasma tendrils and will-o-wisp currents
float gyroidNoise(vec3 p) {
    return dot(sin(p), cos(p.yzx));
}

float plasmaFbm(vec3 p, float t) {
    vec3 q = p;
    q.xz = rot2(t * 0.55 + p.y * 1.4) * q.xz;
    float v = gyroidNoise(q * 3.1 + vec3(0.0, -t * 1.35, 0.0)) * 0.52;
    q.xy = rot2(-t * 0.72 + 1.1) * q.xy;
    v += gyroidNoise(q * 6.2 + vec3(t * 0.6, -t * 2.1, 0.4)) * 0.30;
    v += gyroidNoise(q * 11.4 + vec3(-t * 1.1, -t * 2.8, t * 0.5)) * 0.18;
    return clamp(v * 0.5 + 0.5, 0.0, 1.0);
}

float sdTorus(vec3 p, vec2 t) {
    vec2 q = vec2(length(p.xz) - t.x, p.y);
    return length(q) - t.y;
}

// 3 orthogonal/precessing gimbal rings rotating continuously via uAngle1..3
float mapGimbal(vec3 p, out int ringId) {
    // Ring 1: outer gimbal (tilted pitch + yaw)
    vec3 p1 = p;
    p1.xy = rot2(0.45 + 0.18 * sin(uAngle1 * 0.5)) * p1.xy;
    p1.xz = rot2(uAngle1) * p1.xz;
    p1.yz = rot2(0.95) * p1.yz;
    float d1 = sdTorus(p1, vec2(0.80, 0.042));

    // Ring 2: middle gimbal
    vec3 p2 = p;
    p2.yz = rot2(uAngle2 + 0.35) * p2.yz;
    p2.xy = rot2(uAngle2 * 0.65 + 1.1) * p2.xy;
    float d2 = sdTorus(p2, vec2(0.65, 0.036));

    // Ring 3: inner fast containment ring
    vec3 p3 = p;
    p3.xz = rot2(-uAngle3 * 1.25) * p3.xz;
    p3.yz = rot2(uAngle3 * 0.8 + 0.6) * p3.yz;
    float d3 = sdTorus(p3, vec2(0.51, 0.031));

    ringId = 0;
    float d = d1;
    if (d2 < d) {
        d = d2;
        ringId = 1;
    }
    if (d3 < d) {
        d = d3;
        ringId = 2;
    }
    return d;
}

float mapGimbalDist(vec3 p) {
    int dummy;
    return mapGimbal(p, dummy);
}

vec3 calcNormal(vec3 p) {
    const float eps = 0.0022;
    vec2 h = vec2(eps, -eps);
    return normalize(
        h.xyy * mapGimbalDist(p + h.xyy) +
        h.yyx * mapGimbalDist(p + h.yyx) +
        h.yxy * mapGimbalDist(p + h.yxy) +
        h.xxx * mapGimbalDist(p + h.xxx)
    );
}

// Ray-sphere intersection against centered containment volume
vec2 intersectSphere(vec3 ro, vec3 rd, float radius) {
    float b = dot(ro, rd);
    float c = dot(ro, ro) - radius * radius;
    float disc = b * b - c;
    if (disc < 0.0) {
        return vec2(-1.0);
    }
    float s = sqrt(disc);
    return vec2(-b - s, -b + s);
}

void main() {
    vec2 uv = qt_TexCoord0 * 2.0 - 1.0;
    uv.y = -uv.y;

    float r2 = dot(uv, uv);
    if (r2 > 1.05) {
        fragColor = vec4(0.0);
        return;
    }

    vec3 ro = vec3(0.0, 0.0, 2.45);
    vec3 rd = normalize(vec3(uv, -1.90));

    float inten = clamp(uIntensity, 0.35, 2.2);
    float hoverBoost = 1.0 + uHover * 0.35;
    vec3 c1 = uColorPrimary.rgb;
    vec3 c2 = uColorSecondary.rgb;
    vec3 hotWhite = mix(c2, vec3(1.0, 0.98, 0.95), 0.72);

    // 1. Raymarch 3D Gyroscope Gimbal Rings
    float t = 1.2;
    float hitT = 1e5;
    int hitRing = -1;
    for (int i = 0; i < 32; i++) {
        vec3 p = ro + rd * t;
        int rid;
        float d = mapGimbal(p, rid);
        if (d < 0.0018) {
            hitT = t;
            hitRing = rid;
            break;
        }
        t += d * 0.88;
        if (t > 3.7) {
            break;
        }
    }

    vec3 ringCol = vec3(0.0);
    float ringAlpha = 0.0;
    if (hitRing >= 0) {
        vec3 pos = ro + rd * hitT;
        vec3 n = calcNormal(pos);
        vec3 vDir = normalize(ro - pos);

        // Studio key + cool fill + internal radial plasma bounce lighting
        vec3 keyDir = normalize(vec3(-0.65, 0.85, 0.72));
        vec3 fillDir = normalize(vec3(0.75, -0.45, 0.40));
        vec3 coreDir = normalize(-pos);

        float diffKey = max(dot(n, keyDir), 0.0);
        float diffFill = max(dot(n, fillDir), 0.0);
        float diffCore = max(dot(n, coreDir), 0.0);
        float fresnel = pow(1.0 - max(dot(n, vDir), 0.0), 3.0);

        vec3 halfKey = normalize(keyDir + vDir);
        float specKey = pow(max(dot(n, halfKey), 0.0), 42.0);
        vec3 halfCore = normalize(coreDir + vDir);
        float specCore = pow(max(dot(n, halfCore), 0.0), 18.0);

        // Dark brushed titanium body + bright core inner reflection + subtle ring-id tint
        vec3 metalBase = mix(vec3(0.11, 0.13, 0.17), vec3(0.24, 0.27, 0.34), diffKey * 0.85 + diffFill * 0.35);
        vec3 ringGlowTint = mix(c1, c2, float(hitRing) * 0.35);

        ringCol = metalBase
                + vec3(0.88, 0.92, 0.98) * specKey * 0.85
                + ringGlowTint * (diffCore * 0.75 * inten + specCore * 0.55 * inten) * hoverBoost
                + ringGlowTint * fresnel * (0.35 + 0.30 * uHover);

        // Soft ambient edge AA
        ringAlpha = 1.0;
    }

    // 2. Raymarch Volumetric 3D Plasma / Will-o-Wisp Core + Orbiting Motes
    float coreRadius = 0.41 + 0.025 * sin(uTime * (2.4 + uSpeed)) + uHover * 0.02;
    vec2 sp = intersectSphere(ro, rd, coreRadius);

    vec3 plasmaBehind = vec3(0.0);
    float plasmaAlphaBehind = 0.0;
    vec3 plasmaFront = vec3(0.0);
    float plasmaAlphaFront = 0.0;

    if (sp.y > 0.0) {
        float tStart = max(sp.x, 0.0);
        float tEnd = sp.y;
        const int STEPS = 8;
        float dt = (tEnd - tStart) / float(STEPS);

        for (int i = 0; i < STEPS; i++) {
            float ts = tStart + (float(i) + 0.5) * dt;
            vec3 q = ro + rd * ts;
            float rNorm = length(q) / coreRadius;

            float turb = plasmaFbm(q * (2.4 + 0.4 * inten), uTime * (0.9 + 0.45 * uSpeed));
            // Concentrated hot inner will-o-wisp filament + outer energy membrane
            float coreWeight = exp(-rNorm * rNorm * 3.1);
            float shellRim = pow(rNorm, 2.2) * (0.45 + 0.55 * turb);
            float density = (coreWeight * (0.65 + 0.85 * turb) + shellRim * 0.6) * dt * 3.6 * inten;

            vec3 sampleCol = mix(c1, c2, clamp(turb * 1.15, 0.0, 1.0));
            sampleCol = mix(sampleCol, hotWhite, smoothstep(0.55, 0.95, coreWeight * turb * 1.25));

            float contrib = clamp(density, 0.0, 0.65) * hoverBoost;
            if (ts < hitT) {
                plasmaFront += (1.0 - plasmaAlphaFront) * sampleCol * contrib * 1.45;
                plasmaAlphaFront = clamp(plasmaAlphaFront + contrib * 0.72, 0.0, 1.0);
            } else {
                plasmaBehind += (1.0 - plasmaAlphaBehind) * sampleCol * contrib * 1.45;
                plasmaAlphaBehind = clamp(plasmaAlphaBehind + contrib * 0.72, 0.0, 1.0);
            }
        }

        // Sharp Fresnel containment shell rim at sphere front
        vec3 frontPos = ro + rd * tStart;
        vec3 frontNorm = normalize(frontPos);
        float rim = pow(1.0 - max(dot(frontNorm, -rd), 0.0), 2.6);
        vec3 rimGlow = mix(c1, c2, 0.5) * rim * 0.85 * inten * hoverBoost;
        if (tStart < hitT) {
            plasmaFront += rimGlow * (1.0 - plasmaAlphaFront * 0.5);
            plasmaAlphaFront = clamp(plasmaAlphaFront + rim * 0.55, 0.0, 1.0);
        } else {
            plasmaBehind += rimGlow * (1.0 - plasmaAlphaBehind * 0.5);
            plasmaAlphaBehind = clamp(plasmaAlphaBehind + rim * 0.55, 0.0, 1.0);
        }
    }

    // 3. Soft halo + orbiting energy wisps in outer containment field
    float centerDist = length(uv);
    float radialGlow = exp(-centerDist * centerDist * 5.2) * (0.28 + 0.16 * sin(uTime * 3.0)) * inten * hoverBoost;

    // Composite Back -> Ring -> Front depth-accurately
    vec3 finalCol = mix(c1, c2, 0.4) * radialGlow;
    float finalAlpha = radialGlow * 0.65;

    // Behind-ring plasma contributes only if ring didn't block it
    finalCol = mix(finalCol, plasmaBehind, plasmaAlphaBehind * (1.0 - ringAlpha));
    finalAlpha = max(finalAlpha, plasmaAlphaBehind * (1.0 - ringAlpha));

    // Metallic gimbal ring
    finalCol = mix(finalCol, ringCol, ringAlpha);
    finalAlpha = max(finalAlpha, ringAlpha);

    // Front plasma + Fresnel shell passes cleanly IN FRONT of back rings
    finalCol = plasmaFront + finalCol * (1.0 - plasmaAlphaFront * 0.82);
    finalAlpha = clamp(max(finalAlpha, plasmaAlphaFront), 0.0, 1.0);

    // Soft outer viewport vignette so glow never clips on square edges
    float edgeMask = 1.0 - smoothstep(0.84, 1.0, centerDist);
    finalCol *= edgeMask;
    finalAlpha *= edgeMask;

    fragColor = vec4(finalCol, finalAlpha) * qt_Opacity;
}
