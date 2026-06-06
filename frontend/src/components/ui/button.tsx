import * as React from "react";
import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const buttonVariants = cva(
  "inline-flex items-center justify-center gap-2 whitespace-nowrap text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:pointer-events-none disabled:opacity-50 [&_svg]:pointer-events-none [&_svg]:size-4 [&_svg]:shrink-0",
  {
    variants: {
      variant: {
        default: "bg-examai-orange text-white hover:bg-[#e04a2a] rounded-full",
        secondary: "border border-examai-black text-examai-black bg-white hover:bg-examai-cream rounded-full",
        destructive: "bg-destructive text-destructive-foreground hover:bg-destructive/90 rounded-full",
        outline: "border border-examai-border bg-white text-examai-black hover:bg-examai-cream rounded-full",
        ghost: "hover:bg-examai-cream hover:text-examai-black",
        link: "text-examai-orange underline-offset-4 hover:underline",
        pill: "bg-examai-black text-white rounded-full",
        "pill-inactive": "border border-examai-border bg-white text-examai-black rounded-full hover:bg-examai-cream",
      },
      size: {
        default: "px-6 py-3",
        sm: "px-4 py-1.5 text-sm",
        lg: "px-8 py-3.5",
        icon: "h-10 w-10",
        xs: "px-3 py-1 text-xs",
      },
    },
    defaultVariants: { variant: "default", size: "default" },
  }
);

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement>, VariantProps<typeof buttonVariants> {
  asChild?: boolean;
}

const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, asChild = false, ...props }, ref) => {
    const Comp = asChild ? Slot : "button";
    return <Comp className={cn(buttonVariants({ variant, size, className }))} ref={ref} {...props} />;
  }
);
Button.displayName = "Button";

export { Button, buttonVariants };
