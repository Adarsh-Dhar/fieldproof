import { forwardRef, type InputHTMLAttributes } from "react";

export default forwardRef<HTMLInputElement,
  InputHTMLAttributes<HTMLInputElement>>(function Input(
    { className = "", ...rest }, ref) {
  return <input ref={ref} className={`ui-input ${className}`} {...rest} />;
});
