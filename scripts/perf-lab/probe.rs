
        let screen = draw_in_one_pass(&constants, &uniforms, &[&display]).await;
        let black = draw_in_one_pass(&constants, &uniforms, &[]).await;
        let rect = camera.scissor(target).unwrap();
        let [x, y, w, h] = rect;
        let width = target.width as usize;
        let height = target.height as usize;
        let compare = |kind: &str, a: &[u8], b: &[u8], sample: usize| {
            assert_eq!(a.len(), width * height * 4);
            assert_eq!(b.len(), a.len());
            let mut changed = 0;
            let mut outside = 0;
            let mut max_delta = 0;
            let mut samples = Vec::new();
            let mut bbox = [target.width, target.height, 0, 0];
            for (i, (p, q)) in a.chunks_exact(4).zip(b.chunks_exact(4)).enumerate() {
                if p == q { continue; }
                let (px, py) = ((i % width) as u32, (i / width) as u32);
                let inside = px >= x && px < x+w && py >= y && py < y+h;
                if !inside { outside += 1; }
                changed += 1;
                bbox = [bbox[0].min(px), bbox[1].min(py), bbox[2].max(px), bbox[3].max(py)];
                max_delta = max_delta.max(p.iter().zip(q).map(|(c,d)| c.abs_diff(*d)).max().unwrap());
                if samples.len() < 16 {
                    samples.push((px, py, p, q));
                }
            }
            eprintln!("LAB {}", serde_json::json!({"case":[left,top], "wh":[width,height],"rect":rect, "compare":kind, "sample":sample, "changed":changed, "outside":outside, "max":max_delta, "bbox":bbox, "examples":samples}));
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
        for a in [2u32, 4, 8, 16, 32, 64, 512] {
            let left_edge = x / a * a;
            let top_edge = y / a * a;
            let right_edge = ((x+w).div_ceil(a) * a).min(target.width);
            let bottom_edge = ((y+h).div_ceil(a) * a).min(target.height);
            let expanded = |pass: &mut wgpu::RenderPass<'_>| {
                pass.set_scissor_rect(left_edge, top_edge, right_edge-left_edge, bottom_edge-top_edge);
                full(pass);
                pass.set_scissor_rect(0,0,target.width,target.height);
            };
            let output = draw_in_one_pass(&constants, &uniforms, &[&display, &expanded]).await;
            compare("full vs aligned", &reference, &output, a as usize);
        }
        let next = draw_in_one_pass(&constants, &uniforms, &[&bounded, &display]).await;
        let reverse = draw_in_one_pass(&constants, &uniforms, &[&full, &display]).await;
        compare("restore", &reverse, &next, 0);
    }
}
