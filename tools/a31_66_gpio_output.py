#!/usr/bin/env python3
"""Guard MT6768 interrupt-only virtual pins and propagate GPIO latch errors."""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path

PIN = "6d7e01fd073db14893be84ac3f3bf2bbc1b0145081f2cfd6c03bd0d4e5dec3dc"
NAMES = ("mtk_gpio_set", "mtk_gpio_direction_output", "mtk_gpio_to_irq", "mtk_gpio_set_config")

def extract(src, name):
    start = src.index(" " + name + "(")
    start = src.rindex("\n", 0, start) + 1
    return src[start:src.index("\n}", start)+2]

def once(src, old, new):
    if src.count(old) != 1:
        raise ValueError("source anchor differs: " + old)
    return src.replace(old, new, 1)

def patch(src):
    result = src
    for name in NAMES:
        old = extract(src, name)
        new = old
        if name == "mtk_gpio_set":
            new = once(new, "\tif (gpio >= hw->soc->npins)\n\t\treturn;",
                '\tif (gpio >= hw->soc->npins)\n\t\treturn;\n'
                '\tif (of_device_is_compatible(hw->dev->of_node, "mediatek,mt6768-pinctrl") &&\n'
                '\t    mtk_is_virt_gpio(hw, gpio))\n\t\treturn;')
        elif name == "mtk_gpio_direction_output":
            new = once(new, "\tmtk_gpio_set(chip, gpio, value);",
                '\tif (of_device_is_compatible(hw->dev->of_node, "mediatek,mt6768-pinctrl")) {\n'
                '\t\tconst struct mtk_pin_desc *desc = &hw->soc->pins[gpio];\n'
                '\t\tint ret;\n\n'
                '\t\tif (mtk_is_virt_gpio(hw, gpio))\n\t\t\treturn -ENOTSUPP;\n'
                '\t\tret = mtk_hw_set_value(hw, desc, PINCTRL_PIN_REG_DO, !!value);\n'
                '\t\tif (ret)\n\t\t\treturn ret;\n'
                '\t} else {\n\t\tmtk_gpio_set(chip, gpio, value);\n\t}')
        else:
            anchor = "\tdesc = (const struct mtk_pin_desc *)&hw->soc->pins[offset];"
            new = once(new, anchor, "\tif (offset >= hw->soc->npins)\n\t\treturn -EINVAL;\n\n" + anchor)
        result = once(result, old, new)
    return result

MOCK = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <errno.h>
typedef uint32_t u32;
#define ENOTSUPP 524
#define EINT_NA 65535
#define PINCTRL_PIN_REG_DO 1
#define PIN_CONFIG_INPUT_DEBOUNCE 2
struct mtk_pin_desc { struct {unsigned eint_n;} eint; unsigned number; };
struct soc {unsigned npins; const struct mtk_pin_desc *pins;};
struct dev {void *of_node;};
struct mtk_pinctrl {struct soc *soc;struct dev *dev;void *eint;};
struct gpio_chip {struct mtk_pinctrl *data;int base;};
static int board, writes, dirs, irqs, debounce_calls, fail_latch, fail_dir, last;
static struct mtk_pinctrl *gpiochip_get_data(struct gpio_chip *c){return c->data;}
static int of_device_is_compatible(void *node,const char *compat){(void)node;(void)compat;return board;}
static bool mtk_is_virt_gpio(struct mtk_pinctrl *hw,unsigned gpio){assert(gpio<hw->soc->npins);return gpio>=180;}
static int mtk_hw_set_value(struct mtk_pinctrl *hw,const struct mtk_pin_desc *p,int reg,int val){
 assert(p>=hw->soc->pins && p<hw->soc->pins+hw->soc->npins);assert(reg==PINCTRL_PIN_REG_DO);writes++;last=val;return fail_latch?-EIO:0;
}
static int pinctrl_gpio_direction_output(int gpio){assert(gpio>=0&&gpio<187);dirs++;return fail_dir?-EBUSY:0;}
static int mtk_eint_find_irq(void *e,unsigned n){assert(e&&n!=EINT_NA);irqs++;return 1000+n;}
static int mtk_eint_set_debounce(void *e,unsigned n,u32 debounce){assert(e&&n!=EINT_NA&&debounce==625);debounce_calls++;return 0;}
static unsigned pinconf_to_config_param(unsigned long c){return c&255;}
static unsigned pinconf_to_config_argument(unsigned long c){return c>>8;}
'''
TEST = r'''
int main(void){
 struct mtk_pin_desc pins[187]; for(unsigned i=0;i<187;i++){pins[i].number=i;pins[i].eint.eint_n=i;}
 pins[0].eint.eint_n=EINT_NA;
 struct soc soc={187,pins};struct dev dev={0};struct mtk_pinctrl hw={&soc,&dev,&dev};struct gpio_chip chip={&hw,0};
 unsigned cases=0;
 for(board=0;board<2;board++)for(unsigned g=0;g<190;g++)for(int v=0;v<2;v++)
 for(fail_latch=0;fail_latch<2;fail_latch++)for(fail_dir=0;fail_dir<2;fail_dir++){
  writes=dirs=0;last=-1;
  int ret=mtk_gpio_direction_output(&chip,g,v);
  bool valid=g<187, virt=valid&&board&&g>=180;
  int expected=!valid?-EINVAL:virt?-ENOTSUPP:board&&fail_latch?-EIO:fail_dir?-EBUSY:0;
  if(ret!=expected||writes!=(valid&&!virt)||dirs!=(valid&&!virt&&!(board&&fail_latch))){
   fprintf(stderr,"FAIL board=%d gpio=%u latch=%d dir=%d ret=%d expected=%d\n",board,g,fail_latch,fail_dir,ret,expected);return 1;
  }
  if(writes)assert(last==v);
  writes=0;mtk_gpio_set(&chip,g,v);assert(writes==(valid&&!virt));cases++;
 }
 for(unsigned g=0;g<190;g++){
  irqs=debounce_calls=0;
  int ret=mtk_gpio_to_irq(&chip,g);
  assert(ret==(g>=187?-EINVAL:g==0?-ENOTSUPP:1000+(int)g));
  ret=mtk_gpio_set_config(&chip,g,(625ul<<8)|PIN_CONFIG_INPUT_DEBOUNCE);
  assert(ret==(g>=187?-EINVAL:g==0?-ENOTSUPP:0));
  assert(irqs==(g>0&&g<187)&&debounce_calls==(g>0&&g<187));cases++;
 }
 assert(cases==3230);puts("PASS: 3230 GPIO direction, latch, virtual pin and bounds cases");return 0;
}
'''

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for x in ("source","output","reports"):p.add_argument(x,type=Path)
    a=p.parse_args(); data=a.source.read_bytes()
    if hashlib.sha256(data).hexdigest()!=PIN: raise ValueError("unexpected input")
    src=data.decode(); fixed=patch(src)
    a.reports.mkdir(parents=True,exist_ok=True)
    for label,body in (("before",src),("after",fixed)):
        c=a.reports/(label+".c"); exe=a.reports/(label+".exe")
        c.write_text(MOCK+"\n".join(extract(body,n) for n in NAMES)+TEST)
        subprocess.run(["cc","-std=c11","-Wall","-Wextra","-Werror","-Wno-unused-function",str(c),"-o",str(exe)],check=True)
        r=subprocess.run([str(exe.resolve())],capture_output=True,text=True)
        (a.reports/(label+".log")).write_text(r.stdout+r.stderr);exe.unlink()
        if label=="before" and (r.returncode!=1 or "FAIL board=1" not in r.stderr):raise ValueError("negative control failed")
        if label=="after" and (r.returncode!=0 or "PASS: 3230" not in r.stdout):raise ValueError("regression failed")
    a.output.write_text(fixed)
    (a.reports/"contract.json").write_text(json.dumps({"input_sha256":PIN,"output_sha256":hashlib.sha256(fixed.encode()).hexdigest(),"host_cases":3230,"negative_control_rejected":True,"virtual_pins_output_blocked_for_mt6768":True,"gpio_range_unchanged":True,"registered":False,"hardware_verified":False,"flashable":False},indent=2)+"\n")
if __name__=="__main__":main()
