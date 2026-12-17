#!/bin/sh
# Boot signature probe: appends a per-boot signature line to /home/root/boot_signatures.log
{
  echo "=== boot $(date) up=$(cut -d' ' -f1 /proc/uptime)s"
  echo "underruns=$(dmesg | grep -c 'frame underrun') last=$(dmesg | grep 'frame underrun' | tail -n 1 | cut -c1-40)"
  echo "stateclock=$(dmesg | grep -c 'state clock')"
  echo "svc=$(systemctl is-active scene-description)"
  echo "fps=$(tail -n 1 /home/root/run_gui.log 2>/dev/null | cut -c1-60)"
  echo "geom=$(cat /sys/class/graphics/fb0/virtual_size 2>/dev/null | tr ',' 'x')/$(cat /sys/class/graphics/fb0/stride 2>/dev/null)"
  a=$(grep "vpp_dhub" /proc/interrupts | awk '{print $2}'); sleep 10; b=$(grep "vpp_dhub" /proc/interrupts | awk '{print $2}'); echo "rate=$((b-a))"
  echo "oom=$(dmesg | grep -c 'Out of memory')"
} >> /home/root/boot_signatures.log 2>&1
