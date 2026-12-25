import { forwardRef, type SelectHTMLAttributes } from "react";

export default forwardRef<HTMLSelectElement,
  SelectHTMLAttributes<HTMLSelectElement>>(function Select(
    { className = "", children, ...rest }, ref) {
  return (
    <select ref={ref} className={`ui-input ui-select ${className}`} {...rest}>
      {children}
    </select>
  );
});
