#!/usr/bin/env python3
"""Per-device Paris descriptor and managed A31 GPIO lifetime, using pinned source."""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path

PIN = '1612b640aadb520f986ca69dc1cd2dc955ecee69f2379098fc9be89fa296475c'
TEMPLATE = 'static struct pinctrl_desc mtk_desc = {'
SETUP = '''	/* Setup pins descriptions per SoC types */
	mtk_desc.pins = (const struct pinctrl_pin_desc *)pins;
	mtk_desc.npins = hw->soc->npins;
	mtk_desc.num_custom_params = ARRAY_SIZE(mtk_custom_bindings);
	mtk_desc.custom_params = mtk_custom_bindings;
#ifdef CONFIG_DEBUG_FS
	mtk_desc.custom_conf_items = mtk_conf_items;
#endif
'''
HELPER = '''static struct pinctrl_desc *mtk_paris_alloc_desc(struct device *dev,
						struct pinctrl_pin_desc *pins,
						unsigned int npins)
{
	struct pinctrl_desc *desc;

	desc = devm_kmemdup(dev, &mtk_desc, sizeof(*desc), GFP_KERNEL);
	if (!desc)
		return NULL;
	desc->pins = pins;
	desc->npins = npins;
	desc->num_custom_params = ARRAY_SIZE(mtk_custom_bindings);
	desc->custom_params = mtk_custom_bindings;
#ifdef CONFIG_DEBUG_FS
	desc->custom_conf_items = mtk_conf_items;
#endif
	return desc;
}

'''
NEW_GPIO = '''	/* A31 devres unwinds the GPIO chip before EINT and pinctrl resources. */
	if (of_device_is_compatible(hw->dev->of_node, "mediatek,mt6768-pinctrl"))
		ret = devm_gpiochip_add_data(hw->dev, chip, hw);
	else
		ret = gpiochip_add_data(chip, hw);'''

def replace_once(src, old, new):
    if src.count(old) != 1:
        raise ValueError('unexpected anchor: ' + old[:100])
    return src.replace(old,new,1)

def extract(src, signature):
    start=src.index(signature); return src[start:src.index('\n}',start)+2]

def generate(data):
    if hashlib.sha256(data).hexdigest()!=PIN: raise ValueError('unpinned Paris source')
    src=data.decode(); out=replace_once(src,TEMPLATE,'static const struct pinctrl_desc mtk_desc = {')
    out=replace_once(out,'static int mtk_gpio_get_direction(',HELPER+'static int mtk_gpio_get_direction(')
    out=replace_once(out,'\tret = gpiochip_add_data(chip, hw);',NEW_GPIO)
    out=replace_once(out,'\tstruct pinctrl_pin_desc *pins;\n\tstruct mtk_pinctrl *hw;','\tstruct pinctrl_pin_desc *pins;\n\tstruct pinctrl_desc *desc;\n\tstruct mtk_pinctrl *hw;')
    out=replace_once(out,SETUP,'\tdesc = mtk_paris_alloc_desc(dev, pins, hw->soc->npins);\n\tif (!desc)\n\t\treturn -ENOMEM;\n')
    out=replace_once(out,'devm_pinctrl_register_and_init(&pdev->dev, &mtk_desc, hw,','devm_pinctrl_register_and_init(&pdev->dev, desc, hw,')
    return src,out

MOCK=r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define GFP_KERNEL 0
#define PINCTRL_PINCTRL_DEV "paris"
#define CONFIG_DEBUG_FS 1
struct pinctrl_pin_desc { unsigned number; const char *name; };
struct pinctrl_desc { const struct pinctrl_pin_desc *pins; unsigned npins, num_custom_params; const int *custom_params,*custom_conf_items; };
struct device { int *of_node; };
struct gpio_chip { const char *label; struct device *parent; void (*request)(void),(*free)(void),(*get_direction)(void),(*direction_input)(void),(*direction_output)(void),(*get)(void),(*set)(void),(*to_irq)(void),(*set_config)(void); int base; unsigned ngpio; };
struct soc { unsigned npins; };
struct mtk_pinctrl { struct device *dev; struct soc *soc; struct gpio_chip chip; };
static const int mtk_custom_bindings[]={1,2,3,4,5}, mtk_conf_items[]={6,7};
static int fail_alloc, fail_register, managed_calls, unmanaged_calls, active, cleanup;
static void *devm_kmemdup(struct device *dev,const void *p,size_t len,int flags){(void)dev;(void)flags;if(fail_alloc)return NULL;void *q=malloc(len);assert(q);memcpy(q,p,len);return q;}
static int of_device_is_compatible(int *node,const char *compat){assert(!strcmp(compat,"mediatek,mt6768-pinctrl"));return *node;}
static int gpiochip_add_data(struct gpio_chip *chip,struct mtk_pinctrl *hw){assert(chip==&hw->chip);unmanaged_calls++;if(fail_register)return -EBUSY;active++;return 0;}
static int devm_gpiochip_add_data(struct device *dev,struct gpio_chip *chip,struct mtk_pinctrl *hw){assert(dev==hw->dev && chip==&hw->chip);managed_calls++;if(fail_register)return -EBUSY;active++;cleanup++;return 0;}
static void gpiochip_generic_request(void){} static void gpiochip_generic_free(void){}
static void mtk_gpio_get_direction(void){} static void mtk_gpio_direction_input(void){} static void mtk_gpio_direction_output(void){}
static void mtk_gpio_get(void){} static void mtk_gpio_set(void){} static void mtk_gpio_to_irq(void){} static void mtk_gpio_set_config(void){}
static const struct pinctrl_desc mtk_desc={0};
'''
TEST=r'''
int main(void){
    int a31=1,other=0;struct device a={&a31},b={&other};struct soc s={187};
    struct mtk_pinctrl hw={.dev=&a,.soc=&s};struct pinctrl_pin_desc pins1[2]={{1,"a"},{2,"b"}},pins2[3]={{4,"c"},{5,"d"},{6,"e"}};
    struct pinctrl_desc *one=mtk_paris_alloc_desc(&a,pins1,2),*two=mtk_paris_alloc_desc(&b,pins2,3);
    assert(one&&two&&one!=two&&one->pins==pins1&&one->npins==2&&two->pins==pins2&&two->npins==3);
    assert(one->num_custom_params==5&&one->custom_params==mtk_custom_bindings&&two->custom_conf_items==mtk_conf_items);
    assert(!mtk_desc.pins&&!mtk_desc.npins);free(one);free(two);
    fail_alloc=1;assert(!mtk_paris_alloc_desc(&a,pins1,2));fail_alloc=0;
    unsigned cases=0;
    for(int board=0;board<2;board++)for(fail_register=0;fail_register<2;fail_register++){
      hw.dev=board?&a:&b;managed_calls=unmanaged_calls=active=cleanup=0;
      int ret=mtk_build_gpiochip(&hw);
      assert(ret==(fail_register?-EBUSY:0));assert(managed_calls==board&&unmanaged_calls==!board);
      assert(active==!fail_register&&cleanup==(board&&!fail_register));
      assert(hw.chip.parent==hw.dev&&hw.chip.ngpio==187&&hw.chip.base==-1);
      if(cleanup){active--;cleanup--;assert(!active&&!cleanup);}
      cases++;
    }
    assert(cases==4);puts("PASS: two independent descriptors, allocation failure and four GPIO registration cases");return 0;
}
'''

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for x in ('input','output','reports'):p.add_argument(x,type=Path)
    a=p.parse_args();_,out=generate(a.input.read_bytes());a.reports.mkdir(parents=True,exist_ok=True)
    test=MOCK+HELPER+extract(out,'static int mtk_build_gpiochip(')+'\n'+TEST
    c=a.reports/'paris-test.c'; exe=a.reports/'paris-test';c.write_text(test)
    subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror',str(c),'-o',str(exe)],check=True)
    r=subprocess.run([str(exe.resolve())],capture_output=True,text=True,check=True);exe.unlink();(a.reports/'paris-test.log').write_text(r.stdout)
    a.output.write_text(out)
    (a.reports/'contract.json').write_text(json.dumps({'input_sha256':PIN,'output_sha256':hashlib.sha256(out.encode()).hexdigest(),'descriptor_scope':'per device, all Paris callers','managed_gpio_scope':'MT6768 only','independent_descriptor_cases':2,'allocation_failure_cases':1,'gpio_registration_cases':4,'model_only':True,'driver_registered':False,'hardware_verified':False,'flashable':False},indent=2)+'\n')
if __name__=='__main__': main()
