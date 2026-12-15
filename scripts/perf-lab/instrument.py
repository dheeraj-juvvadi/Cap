from pathlib import Path
import subprocess
here = Path(__file__).parent
src = Path('crates/rendering/src')
cf = src / 'composite_frame.rs'
lib = src / 'lib.rs'
tests = src / 'overlay_layers/native_tests.rs'
base = '6546dda866a58bd28b656673d5942105122cbc72'
for f in (cf, lib, tests):
    subprocess.run(['git','diff','--exit-code',base,'--',f.as_posix()],check=True)
s = cf.read_text().replace('    fn scissor(&self,', '    pub(crate) fn scissor(&self,')
i = s.index('    pub(crate) fn draw_in_bounds(')
s=s[:i]+'''    #[cfg(test)]
    pub(crate) fn lab_draw(
        &self,
        layer: &str,
        pass: &mut wgpu::RenderPass<'_>,
        target: wgpu::Extent3d,
        draw: impl FnOnce(&mut wgpu::RenderPass<'_>),
    ) {
        let mode = std::env::var("LAB_MODE").unwrap_or_else(|_| "both".into());
        if mode == "both" || mode == layer {
            self.draw_in_bounds(pass, target, draw);
        } else {
            draw(pass);
        }
    }
    #[cfg(not(test))]
    pub(crate) fn lab_draw(
        &self,
        _layer: &str,
        pass: &mut wgpu::RenderPass<'_>,
        target: wgpu::Extent3d,
        draw: impl FnOnce(&mut wgpu::RenderPass<'_>),
    ) {
        self.draw_in_bounds(pass, target, draw);
    }
''' + s[i:]
s=s.replace('        pass.set_scissor_rect(x, y, width, height);','''        let left = x & !1;
        let top = y & !1;
        let right = (x + width).next_multiple_of(2).min(target.width);
        let bottom = (y + height).next_multiple_of(2).min(target.height);
        pass.set_scissor_rect(left, top, right - left, bottom - top);''')
cf.write_text(s)
s=tests.read_text()
a=s.index('#[tokio::test]\nasync fn bounded_composites_match_full_draws')
b=s.index('        let screen = draw_in_one_pass(',a)
front=s[a:b].replace('for (left, top, border, shadow) in [','for (left, top, border, shadow) in [\n        (100.25, 90.75, 4.0, 0.0),\n        (101.25, 90.75, 4.0, 100.0),\n        (100.25, 91.75, 4.0, 100.0),\n        (101.25, 91.75, 4.0, 100.0),')
tests.write_text(s+'\n'+front.replace('bounded_composites_match_full_draws_and_restore_the_shared_pass', 'characterize_camera_pixels')+(here/'probe.rs').read_text())
s=lib.read_text()
for layer in ('frame','display','notch','camera_only','camera'):
    s=s.replace('.draw_in_bounds(passes.pass(', '.lab_draw("'+layer+'", passes.pass(', 1)
assert s.count('.lab_draw(')==5
i=s.index('                        changed += 1;',s.index('fn changes_outside_alpha_support('))
s=s[:i]+'''                        if changed < 16 {
                            eprintln!("PIXEL x={x} y={y} base={:?} actual={pixel:?}", &base.data[base_offset..base_offset+4]);
                        }
''' +s[i:]
lib.write_text(s)
