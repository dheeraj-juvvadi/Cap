
        let screen = draw_in_one_pass(&constants, &uniforms, &[&display]).await;
        let black = draw_in_one_pass(&constants, &uniforms, &[]).await;
        let rect = camera.scissor(target).unwrap();
        let [x, y, w, h] = rect;
        let width = target.width as usize;
        let height = target.height as usize;
        let compare = |kind: &str, before: &[u8], after: &[u8], sample: usize| {
            assert_eq!(before.len(), width * height * 4);
            assert_eq!(after.len(), before.len());
            let mut changed = 0;
            let mut edges = [0usize;5];
            let probe_rect = |mask: usize| {
                let px = x.saturating_sub((mask&1) as u32);
                let py = y.saturating_sub(((mask>>1)&1) as u32);
                let right = (x+w+((mask>>2)&1) as u32).min(target.width);
                let bottom = (y+h+((mask>>3)&1) as u32).min(target.height);
                (px,py,right,bottom)
            };
            let (a,b,c,d) = if kind=="edges" {probe_rect(sample)} else {(x,y,x+w,y+h)};
            let mut outside = 0;
            let mut max_delta = 0;
            let mut samples = Vec::new();
            let mut bbox = [target.width, target.height, 0, 0];
            for (i, (p, q)) in before.chunks_exact(4).zip(after.chunks_exact(4)).enumerate() {
                if p == q { continue; }
                let (px, py) = ((i % width) as u32, (i / width) as u32);
                let inside = px >= x && px < x+w && py >= y && py < y+h;
                if !inside { outside += 1; }
                changed += 1;
                bbox = [bbox[0].min(px), bbox[1].min(py), bbox[2].max(px), bbox[3].max(py)];
                max_delta = max_delta.max(p.iter().zip(q).map(|(c,d)| c.abs_diff(*d)).max().unwrap());
                edges[if px==a {0} else if py==b {1} else if px+1==c {2} else if py+1==d {3} else {4}] += 1;
                if samples.len() < (if kind=="edges" && left==100.25 && top==90.75 {512} else {4}) {
                    samples.push((px, py, p, q));
                }
            }
            eprintln!("LAB {}", serde_json::json!({"case":[left,top,shadow],"edges":edges,"bound":[a,b,c,d], "wh":[width,height],"rect":rect, "compare":kind, "sample":sample, "changed":changed, "outside":outside, "max":max_delta, "bbox":bbox, "examples":samples}));
        };
        let reference = draw_in_one_pass(&constants, &uniforms, &[&display, &full]).await;
        let actual = draw_in_one_pass(&constants, &uniforms, &[&display, &bounded]).await;
        compare("screen vs full", &screen, &reference, 0);
        compare("full vs bounded", &reference, &actual, 0);
        let camera_ref = draw_in_one_pass(&constants, &uniforms, &[&full]).await;
        compare("black vs camera", &black, &camera_ref, 0);
        for sample in 1..=6 {
            let repeat = draw_in_one_pass(&constants, &uniforms, &[&display, &full]).await;
            let clipped = draw_in_one_pass(&constants, &uniforms, &[&display, &bounded]).await;
            let isolated = draw_in_one_pass(&constants, &uniforms, &[&full]).await;
            let isolated_bounded = draw_in_one_pass(&constants, &uniforms, &[&bounded]).await;
            compare("full vs full", &reference, &repeat, sample);
            compare("full vs bounded", &repeat, &clipped, sample);
            compare("bounded vs bounded", &actual, &clipped, sample);
            compare("camera vs camera", &camera_ref, &isolated, sample);
            compare("camera vs bounded camera", &isolated, &isolated_bounded, sample);
        }
        for mask in 0..16usize {
            let a = x.saturating_sub((mask&1) as u32);
            let b = y.saturating_sub(((mask>>1)&1) as u32);
            let c = (x+w+((mask>>2)&1) as u32).min(target.width);
            let d = (y+h+((mask>>3)&1) as u32).min(target.height);
            let alternate = |pass: &mut wgpu::RenderPass<'_>| {
                pass.set_scissor_rect(a,b,c-a,d-b);
                full(pass);
                pass.set_scissor_rect(0,0,target.width,target.height);
            };
            let output = draw_in_one_pass(&constants, &uniforms, &[&display,&alternate]).await;
            compare("edges",&reference,&output,mask);
        }
        let next = draw_in_one_pass(&constants, &uniforms, &[&bounded, &display]).await;
        let reverse = draw_in_one_pass(&constants, &uniforms, &[&full, &display]).await;
        compare("restore", &reverse, &next, 0);
    }
}
